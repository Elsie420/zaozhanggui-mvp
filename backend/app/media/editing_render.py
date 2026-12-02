"""Render validated real-footage edit lists, timed captions and selected audio."""
import os
from pathlib import Path
import tempfile

from PIL import ImageFont

from .render import _run, find_font, probe_video
from .schemas import EditPlan


def _ass_time(seconds):
    centiseconds = round(seconds * 100)
    return f"{centiseconds // 360000}:{centiseconds // 6000 % 60:02}:{centiseconds // 100 % 60:02}.{centiseconds % 100:02}"


def _ass_text(value):
    # Disable ASS override markup from uploaded transcripts or merchant text.
    return value.replace("\\", "").replace("{", "(").replace("}", ")").replace("\r", "").replace("\n", "\\N")


def _caption_file(path, plan, title):
    font_path = find_font()
    if not font_path:
        raise RuntimeError("缺少中文字体，无法渲染字幕")
    style = plan["subtitle_style"]
    if style == "serif":
        font_path = next((str(p) for p in (
            Path("/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc"),
            Path("/System/Library/Fonts/Supplemental/Songti.ttc")) if p.is_file()), font_path)
    family = ImageFont.truetype(font_path, 32).getname()[0]
    color, outline, size = ("&H0000EFFF", 3, 42) if style == "bold" else ("&H00FFFFFF", 2, 38)
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 720
PlayResY: 1280
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,{family},{size},{color},&H000000FF,&H00202020,&H80000000,-1,0,0,0,100,100,0,0,1,{outline},1,2,55,55,190,1
Style: Title,{family},42,&H00FFFFFF,&H000000FF,&H00202020,&H80000000,-1,0,0,0,100,100,0,0,1,2,1,8,50,50,90,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    # A compact opening title leaves the food and faces visible.
    events.append(f"Dialogue: 0,0:00:00.00,{_ass_time(min(2.6, plan['duration_seconds']))},Title,,0,0,0,,{_ass_text(title)}\n")
    for subtitle in plan["subtitles"]:
        events.append(f"Dialogue: 1,{_ass_time(subtitle['start'])},{_ass_time(subtitle['end'])},Caption,,0,0,0,,{_ass_text(subtitle['text'])}\n")
    path.write_text(header + "".join(events), encoding="utf-8")
    return font_path


def _filter_path(path):
    return str(path).replace("\\", "\\\\").replace(":", "\\:").replace("'", "'\\''").replace(",", "\\,")


def render_edit(plan, materials, destination, cover, *, title, reference=None, threads=1):
    plan = EditPlan.model_validate(plan).model_dump(mode="json")
    destination, cover = Path(destination), Path(cover)
    sources = {item["asset_id"]: item for item in materials}
    infos = {key: probe_video(item["path"]) if item["kind"] == "video" else {"audio": False}
             for key, item in sources.items()}
    threads = max(1, min(2, threads))
    duration = plan["duration_seconds"]
    with tempfile.TemporaryDirectory(prefix="edit-", dir=os.environ.get("RENDER_TMP_DIR") or None) as folder:
        temp = Path(folder)
        segments = []
        for index, segment in enumerate(plan["segments"]):
            source = sources.get(segment["asset_id"])
            if source is None:
                raise RuntimeError("时间线包含不属于本作品的素材")
            if source["kind"] == "video" and segment["input_start"] + segment["duration"] > infos[segment["asset_id"]]["duration"] + .08:
                raise RuntimeError("时间线片段超出原视频时长")
            part = temp / f"segment-{index}.mp4"
            args = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-threads", str(threads), "-filter_threads", "1", "-filter_complex_threads", "1", "-protocol_whitelist", "file"]
            if source["kind"] == "image":
                args += ["-loop", "1", "-framerate", "30"]
            else:
                args += ["-ss", str(segment["input_start"])]
            args += ["-i", str(Path(source["path"]).resolve())]
            has_audio = infos[segment["asset_id"]]["audio"]
            if not has_audio:
                args += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
            audio_stream = "0:a" if has_audio else "1:a"
            seconds = segment["duration"]
            filters = ("[0:v]setpts=PTS-STARTPTS,scale=720:1280:force_original_aspect_ratio=increase,"
                       "crop=720:1280,setsar=1,fps=30,format=yuv420p[v];"
                       f"[{audio_stream}]asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=stereo,apad,atrim=duration={seconds}[a]")
            args += ["-filter_complex", filters, "-map", "[v]", "-map", "[a]", "-t", str(seconds),
                     "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-maxrate", "3500k", "-bufsize", "7000k",
                     "-c:a", "aac", "-b:a", "128k", "-threads", str(threads), "-movflags", "+faststart", str(part)]
            _run(args, timeout=240)
            segments.append(part)
        concat = temp / "segments.txt"
        concat.write_text("".join("file '" + str(p).replace("'", "'\\''") + "'\n" for p in segments), encoding="utf-8")
        joined = temp / "joined.mp4"
        _run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-protocol_whitelist", "file", "-f", "concat", "-safe", "0",
              "-i", str(concat), "-c", "copy", str(joined)], timeout=60)
        caption = temp / "captions.ass"
        font_path = _caption_file(caption, plan, title)
        args = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-threads", str(threads), "-filter_threads", "1",
                "-protocol_whitelist", "file", "-i", str(joined)]
        if plan["music_source"] == "reference":
            if not reference or not probe_video(reference)["audio"]:
                raise RuntimeError("所选参考视频不包含音轨")
            args += ["-stream_loop", "-1", "-protocol_whitelist", "file", "-i", str(Path(reference).resolve())]
        args += ["-vf", f"subtitles=filename='{_filter_path(caption)}':fontsdir='{_filter_path(Path(font_path).parent)}'",
                 "-map", "0:v"]
        if plan["music_source"] == "none":
            args += ["-an"]
        else:
            args += ["-map", "1:a:0" if plan["music_source"] == "reference" else "0:a:0", "-c:a", "aac", "-b:a", "128k",
                     "-af", f"apad,atrim=duration={duration},afade=t=out:st={max(0, duration - .35)}:d=0.35"]
        args += ["-t", str(duration), "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-maxrate", "3500k", "-bufsize", "7000k",
                 "-threads", str(threads), "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(destination)]
        _run(args, timeout=300)
        _run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-threads", "1", "-protocol_whitelist", "file", "-i", str(destination),
              "-frames:v", "1", "-threads", "1", str(cover)], timeout=30)
    info = probe_video(destination)
    if ((info["width"], info["height"], info["codec"]) != (720, 1280, "h264") or
            abs(info["duration"] - duration) > .2 or info["audio"] != (plan["music_source"] != "none")):
        raise RuntimeError("成片规格校验失败，请调整片段后重试")
