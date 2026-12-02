from io import BytesIO
import math
import shutil
import struct
import subprocess
from types import SimpleNamespace
from uuid import uuid4

from PIL import Image
import pytest

from app.media.analysis import AnalysisUncertain, analyze, normalize_vision
from app.media.editing import build_plan, captions_for, planned
from app.media.editing_render import render_edit
from app.media.render import find_font, probe_video


class SessionStub:
    def commit(self):
        pass


def work(**options):
    return SimpleNamespace(tenant_id=uuid4(), store_id=uuid4(), title="Test dish", selling_points="Fresh",
        price_text="", editing={"mode": "dish", "duration_seconds": 10, "subtitle_style": "clean",
                               "music_source": "original", **options})


def source(tag="dish", *, duration=20, kind="video", audio=True):
    asset_id = str(uuid4())
    return ({"asset_id": asset_id, "kind": kind, "tag": tag, "path": "/unused.mp4"},
            {"asset_id": asset_id, "kind": kind, "tag": tag, "duration": duration, "audio": audio})


@pytest.mark.parametrize("mode", ["dish", "talking", "promo"])
def test_plan_uses_only_uploaded_footage_and_valid_ranges(mode):
    assets, metadata = zip(source("dish"), source("making"), source("person"), source("store"))
    plan, _warnings = build_plan(work(mode=mode), list(assets), {"materials": list(metadata)})
    sources = {row["asset_id"]: row for row in metadata}
    assert sum(row["duration"] for row in plan["segments"]) == pytest.approx(10)
    for segment in plan["segments"]:
        assert segment["asset_id"] in sources
        assert segment["input_start"] >= 0
        assert segment["input_start"] + segment["duration"] <= sources[segment["asset_id"]]["duration"]


def test_short_sources_are_explicitly_repeated_without_hidden_looping():
    asset, meta = source(duration=.7)
    plan, warnings = build_plan(work(), [asset], {"materials": [meta]})
    assert len(plan["segments"]) > 10
    assert all(segment["input_start"] == 0 and segment["duration"] <= .7 for segment in plan["segments"])
    assert any("重复" in warning for warning in warnings)


@pytest.mark.parametrize("duration", [3, 10])
def test_short_same_tag_sources_rotate_after_splitting_and_keep_quality_priority(duration):
    low, low_meta = source(duration=2)
    high, high_meta = source(duration=2)
    analysis = {"materials": [low_meta, high_meta], "vision": {"shots": [
        {"asset_id": low["asset_id"], "timestamp": 0, "quality_score": .2},
        {"asset_id": high["asset_id"], "timestamp": 0, "quality_score": .9}]}}
    plan, warnings = build_plan(work(use_vision=True, duration_seconds=duration), [low, high], analysis)
    segments = plan["segments"]
    assert segments[0]["asset_id"] == high["asset_id"]
    assert {segment["asset_id"] for segment in segments} == {low["asset_id"], high["asset_id"]}
    assert all(first["asset_id"] != second["asset_id"] for first, second in zip(segments, segments[1:]))
    assert sum(segment["duration"] for segment in segments) == pytest.approx(duration)
    assert all(0 <= segment["input_start"] < segment["input_start"] + segment["duration"] <= 2 for segment in segments)
    assert any("重复" in warning for warning in warnings) == (duration > 4)


def test_vision_metadata_is_bounded_and_cannot_break_plan_or_insert_foreign_assets():
    asset, meta = source()
    raw = {"subtitle_style": [], "summary": {"unsafe": "object"}, "shots": [
        {"asset_id": asset["asset_id"], "timestamp": .5, "quality_score": float("nan"), "description": "x" * 1000},
        {"asset_id": asset["asset_id"], "timestamp": float("inf"), "quality_score": 1},
        {"asset_id": str(uuid4()), "timestamp": 0, "quality_score": 1},
        {"asset_id": asset["asset_id"], "timestamp": .5, "description": ["not text"]}]}
    normalized = normalize_vision(raw, [meta])
    assert "subtitle_style" not in normalized
    assert normalized["summary"] == ""
    assert len(normalized["shots"]) == 2
    assert normalized["shots"][0]["quality_score"] == .5
    assert len(normalized["shots"][0]["description"]) == 400
    assert normalized["shots"][1]["description"] == ""
    plan, _warnings = build_plan(work(use_vision=True), [asset], {"materials": [meta], "vision": raw})
    assert plan["subtitle_style"] == "clean"


def test_talking_prefers_continuous_speech_and_aligns_captions_to_source_crop():
    person, person_meta = source("person", duration=15)
    dish, dish_meta = source(duration=12)
    transcript = {"text": "First sentence. Second sentence.", "segments": [
        {"start": 2, "end": 5.5, "text": "First sentence."},
        {"start": 5.7, "end": 8, "text": "Second sentence."}]}
    analysis = {"materials": [person_meta, dish_meta], "transcripts": {person["asset_id"]: transcript}}
    plan, _warnings = build_plan(work(mode="talking", use_asr=True), [dish, person], analysis)
    first = plan["segments"][0]
    assert first["asset_id"] == person["asset_id"]
    assert first["input_start"] == pytest.approx(1.88)
    assert first["input_start"] + first["duration"] >= 8
    assert plan["segments"][1]["asset_id"] == dish["asset_id"]
    assert plan["subtitles"] == [
        {"start": .12, "end": 3.62, "text": "First sentence."},
        {"start": 3.82, "end": 6.12, "text": "Second sentence."}]


def test_subtitles_map_source_timestamps_after_reordering_and_cropping():
    asset, _meta = source()
    plan = {"segments": [
        {"asset_id": "other", "input_start": 0, "duration": 2},
        {"asset_id": asset["asset_id"], "input_start": 5, "duration": 3}]}
    analysis = {"transcripts": {asset["asset_id"]: {"segments": [
        {"start": 4, "end": 6, "text": "Cropped"}, {"start": 7, "end": 9, "text": "End"}]}}}
    assert captions_for(plan, work(), analysis) == [
        {"start": 2, "end": 3, "text": "Cropped"}, {"start": 4, "end": 5, "text": "End"}]


@pytest.mark.parametrize("saved_plan", [False, True])
def test_cached_analysis_and_plan_do_not_require_deleted_provider_config(monkeypatch, tmp_path, saved_plan):
    from app.merchant_ai import service
    monkeypatch.setattr(service, "resolve_model", lambda *_args: pytest.fail("cached work must render locally"))
    asset, meta = source()
    draft, _warnings = build_plan(work(), [asset], {"materials": [meta]})
    item = work(use_vision=True, use_asr=True, use_planner=True, analysis={"materials": [meta]}, steps={
        "vision": {"status": "succeeded", "result": {"summary": "Saved result", "shots": []}},
        f"asr_{asset['asset_id']}": {"status": "succeeded", "result": {"text": "", "segments": []}},
        "planner": {"status": "succeeded", "result": {"segments": draft["segments"]}}})
    if saved_plan:
        item.editing = {**item.editing, "plan": draft, "copy_changed": True}
    analysis = analyze(SessionStub(), item, None, [asset], None, tmp_path)
    result = planned(SessionStub(), item, None, [asset], analysis)
    assert result["duration_seconds"] == 10


def test_uncertain_analysis_is_not_retried_even_if_provider_is_deleted(monkeypatch, tmp_path):
    from app.merchant_ai import service
    monkeypatch.setattr(service, "resolve_model", lambda *_args: pytest.fail("unknown call cannot be resubmitted"))
    asset, meta = source()
    item = work(use_vision=True, analysis={"materials": [meta]}, steps={"vision": {"status": "unknown"}})
    with pytest.raises(AnalysisUncertain, match="重复"):
        analyze(SessionStub(), item, None, [asset], None, tmp_path)


def _ffmpeg(*args):
    result = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-threads", "1",
        "-filter_threads", "1", *map(str, args)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
    assert result.returncode == 0, result.stderr.decode(errors="replace")[-2000:]
    return result.stdout


@pytest.fixture(scope="module")
def colored_sources(tmp_path_factory):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe") or not find_font():
        pytest.skip("FFmpeg and a CJK font are required")
    folder = tmp_path_factory.mktemp("reference-sources")
    red, blue, reference = (folder / name for name in ("red.mp4", "blue.mp4", "reference.mp4"))
    _ffmpeg("-f", "lavfi", "-i", "color=c=red:s=128x224:r=30:d=2", "-f", "lavfi", "-i",
        "sine=frequency=440:sample_rate=44100:duration=2", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", red)
    _ffmpeg("-f", "lavfi", "-i", "color=c=blue:s=128x224:r=30:d=2", "-c:v", "libx264", "-preset", "ultrafast", blue)
    _ffmpeg("-f", "lavfi", "-i", "color=c=green:s=128x224:r=30:d=3", "-f", "lavfi", "-i",
        "sine=frequency=880:sample_rate=44100:duration=3", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", reference)
    return red, blue, reference


def _audio(path, start):
    raw = _ffmpeg("-ss", start, "-i", path, "-t", .25, "-vn", "-ac", "1", "-ar", "8000", "-f", "f32le", "-")
    return struct.unpack("<" + "f" * (len(raw) // 4), raw)


def _tone_power(samples, frequency):
    real = sum(value * math.cos(2 * math.pi * frequency * index / 8000) for index, value in enumerate(samples))
    imag = sum(value * math.sin(2 * math.pi * frequency * index / 8000) for index, value in enumerate(samples))
    return math.hypot(real, imag) / len(samples)


@pytest.mark.parametrize("music_source", ["original", "reference", "none"])
def test_real_edit_keeps_uploaded_pixels_and_selected_audio(tmp_path, colored_sources, music_source):
    red, blue, reference = colored_sources
    first, second = str(uuid4()), str(uuid4())
    materials = [{"asset_id": first, "kind": "video", "tag": "dish", "path": red},
                 {"asset_id": second, "kind": "video", "tag": "dish", "path": blue}]
    plan = {"duration_seconds": 3, "subtitle_style": "clean", "music_source": music_source,
            "subtitles": [], "segments": [
                {"asset_id": first, "input_start": 0, "duration": 1.5, "tag": "dish", "label": "Red"},
                {"asset_id": second, "input_start": 0, "duration": 1.5, "tag": "dish", "label": "Blue"}]}
    output, cover = tmp_path / "result.mp4", tmp_path / "cover.jpg"
    render_edit(plan, materials, output, cover, title="Test", reference=reference)
    info = probe_video(output)
    assert (info["width"], info["height"], info["codec"]) == (720, 1280, "h264")
    assert info["duration"] == pytest.approx(3, abs=.08)
    assert info["audio"] == (music_source != "none")
    assert Image.open(cover).size == (720, 1280)
    for timestamp, channel in ((.4, 0), (2.2, 2)):
        raw = _ffmpeg("-ss", timestamp, "-i", output, "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-")
        pixel = Image.open(BytesIO(raw)).convert("RGB").getpixel((360, 640))
        assert pixel[channel] > 180 and pixel[2 if channel == 0 else 0] < 50
    if music_source == "original":
        assert _tone_power(_audio(output, .4), 440) > .02
        silent = _audio(output, 2.1)
        assert math.sqrt(sum(value * value for value in silent) / len(silent)) < .003
    elif music_source == "reference":
        for start in (.4, 2.1):
            samples = _audio(output, start)
            assert _tone_power(samples, 880) > .02
            assert _tone_power(samples, 880) > _tone_power(samples, 440) * 10


def test_fractional_short_cuts_do_not_accumulate_timeline_drift(tmp_path, colored_sources):
    red, blue, _reference = colored_sources
    identifiers = [str(uuid4()), str(uuid4())]
    materials = [{"asset_id": asset_id, "kind": "video", "tag": "dish", "path": path}
                 for asset_id, path in zip(identifiers, (red, blue))]
    plan = {"duration_seconds": .413 * 16, "subtitle_style": "clean", "music_source": "none", "subtitles": [],
            "segments": [{"asset_id": identifiers[index % 2], "input_start": 0, "duration": .413,
                          "tag": "dish", "label": "Cut"} for index in range(16)]}
    output, cover = tmp_path / "result.mp4", tmp_path / "cover.jpg"
    render_edit(plan, materials, output, cover, title="Test")
    # This frame is inside the thirteenth red shot, away from either cut.
    raw = _ffmpeg("-ss", .413 * 12 + .08, "-i", output, "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-")
    pixel = Image.open(BytesIO(raw)).convert("RGB").getpixel((360, 640))
    assert pixel[0] > 180 and pixel[2] < 50
