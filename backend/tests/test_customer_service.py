"""Customer service uses host sessions and real PostgreSQL isolation."""
from dataclasses import dataclass
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.customer_service import service
from app.customer_service.models import CustomerConversation, CustomerMessage, CustomerReplyJob
from app.customer_service.routes import router
from app.models import Membership, User
from app.services.common import Actor
from test_business_flow import system, owner, admin


@pytest.fixture
def cs(system):
    sessions, settings, client = system
    if not any(getattr(route, "path", "") == "/api/v1/customer-service/conversations" for route in client.app.routes):
        client.app.include_router(router)
    headers = owner(client)
    with sessions() as session:
        user = session.scalar(select(User).where(User.login_name == "owner"))
        member = session.scalar(select(Membership).where(Membership.user_id == user.id))
        actor = Actor(user.id, member.tenant_id, member.store_id, member.id, user.display_name)
    return sessions, settings, client, headers, actor


def receive(client, headers, **changes):
    payload = {"platform": "douyin", "customer_id": str(uuid4()), "customer_name": "老顾客",
               "event_id": str(uuid4()), "text": "今天几点营业", "generate_reply": False, **changes}
    response = client.post("/api/v1/customer-service/mock/messages", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    return response.json(), payload


@dataclass(frozen=True)
class Endpoint:
    version: int = 1
    model: str = "test-model"

    @property
    def snapshot(self):
        return {"backend": "compatible", "model": self.model, "base_url": "https://example.test", "version": self.version}


def fake_model(monkeypatch, complete=None):
    endpoint = Endpoint()
    monkeypatch.setattr(service, "resolve_model", lambda *args: endpoint)
    monkeypatch.setattr(service, "chat_json", complete or (lambda *args, **kwargs: {"reply": "请稍等，我帮您确认。", "handoff": False}))
    return endpoint


def test_owner_auth_csrf_and_callbacks_fail_closed(cs):
    _, _, client, headers, _ = cs
    client.cookies.clear()
    assert client.get("/api/v1/customer-service/conversations").status_code == 401
    admin(client)
    assert client.get("/api/v1/customer-service/conversations").status_code == 403
    headers = owner(client)
    assert client.put("/api/v1/customer-service/settings", json={"name": "店"}).status_code == 403
    response = client.post("/api/v1/customer-service/callbacks/douyin", headers=headers, json={})
    assert response.status_code == 503
    assert "未接收或发送" in response.text
    platforms = client.get("/api/v1/customer-service/platforms").json()
    assert len(platforms) == 3 and all(not item["live_ready"] and item["mode"] == "mock" for item in platforms)


def test_event_dedup_memory_manual_reply_and_store_isolation(cs):
    sessions, _, client, headers, actor = cs
    result, payload = receive(client, headers)
    cid = result["conversation_id"]
    duplicate = client.post("/api/v1/customer-service/mock/messages", headers=headers, json=payload)
    assert duplicate.json()["duplicate"] is True
    assert client.post("/api/v1/customer-service/mock/messages", headers=headers, json={**payload, "text": "别的消息"}).status_code == 409
    detail = client.get(f"/api/v1/customer-service/conversations/{cid}").json()
    response = client.patch(f"/api/v1/customer-service/conversations/{cid}", headers=headers,
                            json={"memory": "不吃辣", "expected_revision": detail["revision"]})
    assert response.status_code == 200 and response.json()["memory"] == "不吃辣"
    assert client.patch(f"/api/v1/customer-service/conversations/{cid}", headers=headers,
                        json={"memory": "旧备注", "expected_revision": detail["revision"]}).status_code == 409
    reply = {"request_id": str(uuid4()), "text": "已帮您备注少辣"}
    first = client.post(f"/api/v1/customer-service/mock/conversations/{cid}/reply", headers=headers, json=reply)
    second = client.post(f"/api/v1/customer-service/mock/conversations/{cid}/reply", headers=headers, json=reply)
    assert first.json()["message_id"] == second.json()["message_id"]
    value = client.get(f"/api/v1/customer-service/conversations/{cid}").json()
    assert value["auto_reply"] is False and value["memory"] == "不吃辣"
    other = Actor(actor.user_id, uuid4(), uuid4(), actor.membership_id, "另一个老板")
    with sessions() as session:
        with pytest.raises(HTTPException) as error:
            service.conversation_for(session, other, UUID(cid))
        assert error.value.status_code == 404
        assert list(session.scalars(service.scoped(CustomerConversation, other))) == []
    assert len(value["messages"]) == 2


def test_model_absent_stays_pending_and_handoff_rule_does_not_call_model(cs, monkeypatch):
    sessions, settings, client, headers, actor = cs
    monkeypatch.setattr(service, "resolve_model", lambda *args: None)
    monkeypatch.setattr(service, "chat_json", lambda *args, **kwargs: pytest.fail("unexpected paid call"))
    result, _ = receive(client, headers)
    pending = service.generate(sessions, actor, settings, UUID(result["conversation_id"]))
    assert pending["status"] == "needs_model"
    result, _ = receive(client, headers, text="吃完过敏了，我要退款")
    outcome = service.generate(sessions, actor, settings, UUID(result["conversation_id"]))
    assert outcome["status"] == "replied" and outcome["handoff"] is True
    detail = client.get("/api/v1/customer-service/conversations/" + result["conversation_id"]).json()
    assert detail["auto_reply"] is False and detail["messages"][-1]["role"] == "handoff_rule"


def test_reservation_blocks_duplicate_call_and_model_receives_memory(cs, monkeypatch):
    sessions, settings, client, headers, actor = cs
    result, _ = receive(client, headers)
    cid = UUID(result["conversation_id"])
    detail = client.get(f"/api/v1/customer-service/conversations/{cid}").json()
    client.patch(f"/api/v1/customer-service/conversations/{cid}", headers=headers,
                 json={"memory": "喜欢靠窗", "expected_revision": detail["revision"]})
    calls = []
    def complete(endpoint, messages, **kwargs):
        calls.append(messages)
        assert service.generate(sessions, actor, settings, cid)["status"] == "processing"
        return {"reply": "可以为您备注座位偏好。", "handoff": False}
    fake_model(monkeypatch, complete)
    assert service.generate(sessions, actor, settings, cid)["status"] == "replied"
    assert "喜欢靠窗" in calls[0][1]["content"]
    assert service.generate(sessions, actor, settings, cid)["status"] == "no_pending_message"
    assert len(calls) == 1


@pytest.mark.parametrize("change", ["memory", "manual", "message", "settings", "model"])
def test_changes_during_generation_discard_stale_reply(cs, monkeypatch, change):
    sessions, settings, client, headers, actor = cs
    result, payload = receive(client, headers)
    cid = UUID(result["conversation_id"])
    current = {"endpoint": Endpoint()}
    monkeypatch.setattr(service, "resolve_model", lambda *args: current["endpoint"])
    def complete(*args, **kwargs):
        with sessions.begin() as session:
            if change == "memory":
                row = service.conversation_for(session, actor, cid)
                service.update_conversation(session, actor, cid, {"memory": "新偏好", "expected_revision": row.revision})
            elif change == "manual":
                service.manual_reply(session, actor, cid, {"request_id": str(uuid4()), "text": "店长处理中"})
            elif change == "message":
                service.receive(session, actor, {**payload, "event_id": str(uuid4()), "text": "又来一条消息", "account_id": "mock-store"})
            elif change == "settings":
                service.save_settings(session, actor, {"name": "新店名", "hours": "", "address": "", "phone": "", "extra": ""})
            else:
                current["endpoint"] = Endpoint(version=2)
        return {"reply": "过期答复", "handoff": False}
    monkeypatch.setattr(service, "chat_json", complete)
    assert service.generate(sessions, actor, settings, cid)["status"] == "discarded"
    with sessions() as session:
        rows = list(session.scalars(select(CustomerMessage).where(CustomerMessage.conversation_id == cid)))
        assert all(row.text != "过期答复" for row in rows)
        assert session.scalar(select(CustomerReplyJob).where(CustomerReplyJob.conversation_id == cid)).state == "discarded"


def test_delete_removes_memory_messages_and_jobs(cs, monkeypatch):
    sessions, settings, client, headers, actor = cs
    result, _ = receive(client, headers)
    cid = UUID(result["conversation_id"])
    fake_model(monkeypatch)
    service.generate(sessions, actor, settings, cid)
    assert client.delete(f"/api/v1/customer-service/conversations/{cid}", headers=headers).status_code == 204
    assert client.get(f"/api/v1/customer-service/conversations/{cid}").status_code == 404
    with sessions() as session:
        assert session.scalar(select(CustomerMessage).where(CustomerMessage.conversation_id == cid)) is None
        assert session.scalar(select(CustomerReplyJob).where(CustomerReplyJob.conversation_id == cid)) is None


def test_invalid_model_response_is_retained_for_manual_reply(cs, monkeypatch):
    sessions, settings, client, headers, actor = cs
    result, _ = receive(client, headers)
    fake_model(monkeypatch, lambda *args, **kwargs: {"reply": "", "handoff": "false"})
    cid = UUID(result["conversation_id"])
    assert service.generate(sessions, actor, settings, cid)["status"] == "failed"
    detail = client.get(f"/api/v1/customer-service/conversations/{cid}").json()
    assert len(detail["messages"]) == 1 and detail["messages"][0]["role"] == "customer"
