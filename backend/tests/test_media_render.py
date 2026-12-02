import importlib.util
from pathlib import Path
import shutil

import pytest


def test_media_render_exists():
    assert importlib.util.find_spec("app.media.render") is not None


def test_local_image_render_has_exact_dimensions_and_text_can_change_without_provider(tmp_path):
    from PIL import Image
    from app.media.render import render_image, find_font
    if not find_font():
        pytest.skip("CJK font unavailable")
    source = tmp_path / "source.png"
    Image.new("RGB", (128, 128), "#264c2a").save(source)
    first, cover = tmp_path / "first.jpg", tmp_path / "cover.jpg"
    render_image(source, first, cover, title="今日好味", selling_points="现做热食\n堂食外带", price_text="¥38", photo=None)
    assert Image.open(first).size == (900, 1200)
    assert Image.open(cover).size == (720, 1280)
    second = tmp_path / "second.jpg"
    render_image(source, second, cover, title="午餐好味", selling_points="现做热食", price_text="¥39", photo=None)
    assert first.read_bytes() != second.read_bytes()


@pytest.mark.parametrize("kind", ["image", "video"])
def test_copy_layout_rejects_fifty_short_lines_before_rendering(kind):
    from app.media.render import find_font, validate_copy_layout
    if not find_font():
        pytest.skip("CJK font unavailable")
    validate_copy_layout(kind, title="午餐", selling_points="现做热食\n堂食外带", price_text="38元")
    with pytest.raises(RuntimeError, match="文案"):
        validate_copy_layout(kind, title="午餐", selling_points="\n".join(["鲜"] * 50), price_text="38元")


def test_invalid_image_is_rejected_before_storage(tmp_path):
    from app.media.storage import validate_material, MediaStorageError
    bad = tmp_path / "fake.jpg"
    bad.write_bytes(b"not an image")
    with pytest.raises(MediaStorageError):
        validate_material(bad, "image/jpeg")


def test_storage_quota_and_generated_paths(tmp_path):
    from app.media.storage import Storage, MediaStorageError
    from uuid import uuid4
    storage = Storage(tmp_path, limit_bytes=10)
    with storage.reserve(6):
        path = storage.path(uuid4(), ".jpg")
        path.write_bytes(b"123456")
    with pytest.raises(MediaStorageError, match="空间"):
        with storage.reserve(5):
            pass
    with pytest.raises(MediaStorageError):
        storage.resolve("../escape")


@pytest.mark.parametrize("real_count", range(1, 11))
@pytest.mark.parametrize("ai_position", ["first", "middle", "last"])
def test_ai_shot_is_exactly_four_seconds_after_frame_rounding(real_count, ai_position):
    from app.media.render import _video_frame_counts
    sources = [(Path(f"real-{index}.jpg"), "image") for index in range(real_count)]
    position = {"first": 0, "middle": real_count // 2, "last": real_count}[ai_position]
    sources.insert(position, (Path("ai.mp4"), "video", 4))
    counts = _video_frame_counts(sources)
    assert len(counts) == len(sources)
    assert sum(counts) == 600
    assert counts[position] == 120
    assert all(count > 0 for count in counts)


def test_video_cta_covers_final_sixty_frames_across_short_last_segments(tmp_path, monkeypatch):
    from app.media import render
    monkeypatch.setattr(render.shutil, "which", lambda name: name)
    monkeypatch.setattr(render, "_draw_block", lambda *args, **kwargs: None)
    monkeypatch.setattr(render, "probe_video", lambda path: {"width": 720, "height": 1280, "codec": "h264", "audio": False, "duration": 20})
    commands = []
    monkeypatch.setattr(render, "_run", lambda args, **kwargs: commands.append(args))
    sources = [(tmp_path / "ai.mp4", "video", 4)] + [(tmp_path / f"real-{index}.jpg", "image") for index in range(9)]
    render.render_video(sources, tmp_path / "output.mp4", tmp_path / "cover.jpg", title="午餐", selling_points="现做", price_text="38元")
    segments = [args for args in commands if "-filter_complex" in args]
    cta_segments = [args for args in segments if "[2:v]" in args[args.index("-filter_complex") + 1]]
    assert len(cta_segments) == 2
    assert [int(args[args.index("-frames:v") + 1]) for args in cta_segments] == [53, 53]
    assert "gte(n,46)" in cta_segments[0][cta_segments[0].index("-filter_complex") + 1]
    assert "gte(n,0)" in cta_segments[1][cta_segments[1].index("-filter_complex") + 1]


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg/ffprobe unavailable")
def test_real_photo_video_is_twenty_seconds_silent_vertical_h264(tmp_path):
    from PIL import Image
    from app.media.render import render_video, probe_video, find_font
    if not find_font():
        pytest.skip("CJK font unavailable")
    photo = tmp_path / "dish.jpg"
    Image.new("RGB", (300, 200), "#a25b2d").save(photo)
    result, cover = tmp_path / "video.mp4", tmp_path / "cover.jpg"
    render_video([(photo, "image")], result, cover, title="午餐", selling_points="现做", price_text="", threads=1)
    info = probe_video(result)
    assert info["width"] == 720 and info["height"] == 1280
    assert info["codec"] == "h264" and not info["audio"]
    assert 19.9 <= info["duration"] <= 20.1
