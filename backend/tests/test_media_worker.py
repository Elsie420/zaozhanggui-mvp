import base64
from io import BytesIO
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import select, func

from test_business_flow import system, owner
from test_media_api import configure, photo_bytes


def test_media_heartbeat_uses_storage_path_without_runtime_settings(tmp_path):
    from app.media.worker import _heartbeat_loop

    class StopAfterWait:
        stopped = False

        def is_set(self):
            return self.stopped

        def set(self):
            self.stopped = True

        def wait(self, _seconds):
            self.stopped = True

    _heartbeat_loop(StopAfterWait(), tmp_path)
    assert (tmp_path / ".worker-heartbeat").is_file()


@pytest.mark.parametrize("missing", ["dish", "making", "store"])
def test_ai_video_shot_follows_category_order_and_preserves_upload_order(tmp_path, monkeypatch, missing):
    """Capture the real renderer boundary without a database or provider call."""
    from contextlib import nullcontext
    from types import SimpleNamespace
    from app.media import worker

    tags = [tag for tag in ("store", "making", "dish", "store", "making", "dish") if tag != missing]
    assets = {}
    refs = []
    for index, tag in enumerate(tags):
        asset_id = uuid4()
        path = tmp_path / f"real-{index}.jpg"
        path.touch()
        refs.append({"asset_id": str(asset_id), "tag": tag})
        assets[asset_id] = SimpleNamespace(storage_key=path.name, kind="image")
    generated = tmp_path / "ai.mp4"
    generated.touch()
    rank = {"dish": 0, "making": 1, "store": 2}
    ordered_refs = sorted(refs, key=lambda ref: rank[ref["tag"]])
    responses = iter([assets[UUID(ref["asset_id"])] for ref in ordered_refs] + [None])
    session = SimpleNamespace(scalar=lambda query: next(responses), commit=lambda: None)
    storage = SimpleNamespace(root=tmp_path, ensure=lambda: None, resolve=lambda name: tmp_path / name,
                              reserve=lambda size: nullcontext())
    monkeypatch.setattr(worker, "storage_for", lambda settings: storage)
    monkeypatch.setattr(worker, "_generation", lambda *args: generated)
    monkeypatch.setattr(worker, "validate_material", lambda *args: {})
    monkeypatch.setattr(worker, "_save_asset", lambda *args: SimpleNamespace(id=uuid4()))
    captured = []
    def render(sources, output, cover, **kwargs):
        captured.extend(sources)
        output.touch()
        cover.touch()
    monkeypatch.setattr(worker, "render_video", render)
    work = SimpleNamespace(id=uuid4(), tenant_id=uuid4(), store_id=uuid4(), assets=refs, allow_ai=True,
                           kind="video", title="午餐", selling_points="现做", price_text="38元")
    worker._execute(session, work, SimpleNamespace(media_ffmpeg_threads=1), None)

    expected = [(assets[UUID(ref["asset_id"])].storage_key, "image") for ref in ordered_refs]
    insert_at = sum(rank[ref["tag"]] < rank[missing] for ref in ordered_refs)
    expected.insert(insert_at, (generated.name, "video", 4))
    assert [(source[0].name, *source[1:]) for source in captured] == expected


def create_image(client, headers):
    result = client.post("/api/v1/media/works", headers=headers, json={"kind": "image", "title": "午餐", "selling_points": "现做", "price_text": "38元"})
    assert result.status_code == 202, result.text
    return result.json()["id"]


def test_real_local_image_worker_and_rerender_never_repeat_paid_call(system, tmp_path):
    from app.media.worker import process_one
    from app.media.provider import MediaProvider
    from app.media.models import MediaStep
    from PIL import Image
    sessions, settings, client = configure(system, tmp_path)
    headers = owner(client)
    work_id = create_image(client, headers)
    source = BytesIO()
    Image.new("RGB", (300, 300), "green").save(source, "PNG")
    calls = []
    def transport(request):
        calls.append(request.url.path)
        return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(source.getvalue()).decode()}]})
    with httpx.Client(transport=httpx.MockTransport(transport)) as network:
        provider = MediaProvider(settings.media_base_url, "test-key", client=network)
        assert process_one(sessions, settings, provider=provider, raise_errors=True)
        first = client.get("/api/v1/media/works/" + work_id).json()
        assert first["status"] == "succeeded", first
        assert client.get(first["output_url"]).status_code == 200
        old_bytes = client.get(first["output_url"]).content
        settings.media_api_key = None
        headers["Idempotency-Key"] = str(uuid4())
        edited = client.post(f"/api/v1/media/works/{work_id}/render", headers=headers,
                             json={"title": "新标题", "selling_points": "原料现做", "price_text": "39元"})
        assert edited.status_code == 202, edited.text
        assert process_one(sessions, settings, provider=provider, raise_errors=True)
        updated = client.get("/api/v1/media/works/" + work_id).json()
        assert updated["status"] == "succeeded"
        assert client.get(updated["output_url"]).content != old_bytes
        assert client.get(first["output_url"]).status_code == 200
    assert calls == ["/v1/images/generations"]
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(MediaStep)) == 1


def test_lost_ack_is_unknown_and_retry_cannot_double_charge(system, tmp_path):
    from app.media.worker import process_one
    from app.media.provider import MediaProvider
    sessions, settings, client = configure(system, tmp_path)
    headers = owner(client)
    work_id = create_image(client, headers)
    calls = []
    def transport(request):
        calls.append(request.method)
        raise httpx.ReadTimeout("lost", request=request)
    with httpx.Client(transport=httpx.MockTransport(transport)) as network:
        assert process_one(sessions, settings, provider=MediaProvider(settings.media_base_url, "test-key", client=network))
    row = client.get("/api/v1/media/works/" + work_id).json()
    assert row["status"] == "unknown" and "test-key" not in str(row)
    headers["Idempotency-Key"] = str(uuid4())
    assert client.post(f"/api/v1/media/works/{work_id}/retry", headers=headers).status_code == 409
    assert calls == ["POST"]


def test_restart_after_submitting_is_unknown_without_any_post(system, tmp_path):
    from app.media.models import MediaStep, MediaWork
    from app.media.worker import process_one
    from app.media.provider import MediaProvider
    from datetime import datetime
    from zoneinfo import ZoneInfo
    sessions, settings, client = configure(system, tmp_path)
    headers = owner(client)
    work_id = create_image(client, headers)
    with sessions.begin() as session:
        work = session.get(MediaWork, work_id)
        work.status = "running"
        session.add(MediaStep(tenant_id=work.tenant_id, store_id=work.store_id, work_id=work.id,
                              step_key="image_background", status="submitting", budget_date=datetime.now(ZoneInfo("Asia/Shanghai")).date()))
    calls = []
    with httpx.Client(transport=httpx.MockTransport(lambda req: calls.append(req))) as network:
        process_one(sessions, settings, provider=MediaProvider(settings.media_base_url, "key", client=network))
    assert not calls
    assert client.get("/api/v1/media/works/" + work_id).json()["status"] == "unknown"


def test_video_original_request_id_is_polled_after_restart(system, tmp_path):
    from app.media.models import MediaStep, MediaWork
    from app.media.worker import process_one
    from app.media.provider import MediaProvider
    from datetime import datetime
    from zoneinfo import ZoneInfo
    sessions, settings, client = configure(system, tmp_path)
    # Seed recovered work; rendering is deliberately not reached while provider pending.
    with sessions.begin() as session:
        from app.models import Membership
        member = session.scalar(select(Membership))
        work = MediaWork(tenant_id=member.tenant_id, store_id=member.store_id, kind="video", title="午餐", status="running", assets=[], allow_ai=True)
        session.add(work); session.flush()
        work_id = str(work.id)
        session.add(MediaStep(tenant_id=work.tenant_id, store_id=work.store_id, work_id=work.id, step_key="video_shot",
                              status="polling", provider_request_id="original_123", budget_date=datetime.now(ZoneInfo("Asia/Shanghai")).date()))
    calls = []
    def transport(request):
        calls.append((request.method, request.url.path))
        return httpx.Response(200, json={"task": {"status": "processing"}})
    with httpx.Client(transport=httpx.MockTransport(transport)) as network:
        process_one(sessions, settings, provider=MediaProvider(settings.media_base_url, "key", client=network), raise_errors=True)
    assert calls == [("GET", "/hailuo/v2/query/video_generation/original_123")]
    with sessions() as session:
        assert session.get(MediaWork, work_id).status == "running"


def test_full_quota_stops_before_any_paid_post(system, tmp_path):
    from app.media.worker import process_one
    from app.media.provider import MediaProvider
    sessions, settings, client = configure(system, tmp_path)
    work_id = create_image(client, owner(client))
    settings.media_storage_limit_mb = 1
    calls = []
    with httpx.Client(transport=httpx.MockTransport(lambda req: calls.append(req))) as network:
        process_one(sessions, settings, provider=MediaProvider(settings.media_base_url, "key", client=network))
    assert not calls
    assert client.get("/api/v1/media/works/" + work_id).json()["status"] == "failed"


def test_polling_deadline_releases_queue_and_retry_keeps_original_id(system, tmp_path):
    from app.media.models import MediaStep, MediaWork
    from app.media.worker import process_one
    from app.media.provider import MediaProvider
    from datetime import datetime
    from zoneinfo import ZoneInfo
    sessions, settings, client = configure(system, tmp_path)
    headers = owner(client)
    with sessions.begin() as session:
        from app.models import Membership
        member = session.scalar(select(Membership))
        work = MediaWork(tenant_id=member.tenant_id, store_id=member.store_id, kind="video", title="午餐", status="running", assets=[], allow_ai=True)
        session.add(work); session.flush()
        work_id = str(work.id)
        session.add(MediaStep(tenant_id=work.tenant_id, store_id=work.store_id, work_id=work.id, step_key="video_shot", status="polling",
                              provider_request_id="original_456", result={"poll_started_at": 1}, budget_date=datetime.now(ZoneInfo("Asia/Shanghai")).date()))
    calls = []
    with httpx.Client(transport=httpx.MockTransport(lambda req: calls.append(req))) as network:
        process_one(sessions, settings, provider=MediaProvider(settings.media_base_url, "key", client=network))
    assert not calls
    assert client.get("/api/v1/media/works/" + work_id).json()["status"] == "failed"
