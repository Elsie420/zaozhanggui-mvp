"""One local template. Text is rendered exactly with Pillow, never by the AI."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFont, ImageOps


def find_font():
    candidates = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
        "C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/msyh.ttc",
    ]
    return next((p for p in candidates if Path(p).is_file()), None)


def _run(args, timeout=180):
    try:
        result = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=timeout, check=False,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError("本地媒体处理不可用或超时") from None
    if result.returncode:
        raise RuntimeError("本地素材无法处理，请更换素材后重试")
    return result.stdout


def probe_video(path):
    raw = _run(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_streams", "-show_format",
                "-of", "json", str(Path(path).resolve())], timeout=20)
    try:
        data = json.loads(raw)
        stream = next(s for s in data["streams"] if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic"))
        info = {"width": int(stream["width"]), "height": int(stream["height"]), "codec": stream["codec_name"],
                "duration": float(data["format"]["duration"]), "format": data["format"]["format_name"],
                "audio": any(s.get("codec_type") == "audio" for s in data["streams"])}
    except (KeyError, ValueError, TypeError, StopIteration):
        raise RuntimeError("视频信息无效") from None
    # Probe metadata is insufficient: decode a real frame with network protocols disabled.
    _run(["ffmpeg", "-v", "error", "-nostdin", "-threads", "1", "-protocol_whitelist", "file", "-i", str(Path(path).resolve()),
          "-frames:v", "1", "-an", "-f", "null", "-"], timeout=25)
    return info


def _text_lines(draw, text, font, width):
    lines = []
    for paragraph in text.split("\n"):
        line = ""
        for char in paragraph:
            if line and draw.textlength(line + char, font=font) > width:
                lines.append(line)
                line = char
            else:
                line += char
        lines.append(line)
    return lines


def _draw_block(draw, text, bounds, *, max_size, min_size=14, fill="white"):
    if not text:
        return
    font_path = find_font()
    if not font_path:
        raise RuntimeError("缺少中文字体，暂不能制作媒体")
    x, y, width, height = bounds
    for size in range(max_size, min_size - 1, -1):
        font = ImageFont.truetype(font_path, size)
        lines = _text_lines(draw, text, font, width)
        spacing = int(size * 1.35)
        if len(lines) * spacing <= height:
            break
    else:
        raise RuntimeError("文案超出模板可显示范围，请缩短后重试")
    for line in lines:
        draw.text((x, y), line, font=font, fill=fill, stroke_width=0)
        y += spacing


def _overlay(size, title, selling_points, price_text):
    width, height = size
    overlay = Image.new("RGBA", size)
    draw = ImageDraw.Draw(overlay)
    # Fixed generous areas keep exact owner-entered copy legible on mobile.
    for y in range(height):
        if y < height * .28:
            alpha = int(190 * (1 - y / (height * .28)))
        elif y > height * .60:
            alpha = int(225 * ((y / height - .60) / .40))
        else:
            alpha = 0
        draw.line((0, y, width, y), fill=(12, 18, 15, alpha))
    margin = int(width * .07)
    _draw_block(draw, title, (margin, height * .06, width - 2 * margin, height * .18), max_size=int(width * .075))
    _draw_block(draw, selling_points, (margin, height * .70, width - 2 * margin, height * .17), max_size=int(width * .039))
    _draw_block(draw, price_text, (margin, height * .89, width - 2 * margin, height * .09), max_size=int(width * .065), fill="#ffd99b")
    return overlay


def validate_copy_layout(kind, *, title, selling_points, price_text):
    sizes = [(900, 1200), (720, 1280)] if kind == "image" else [(720, 1280)]
    for size in sizes:
        # Use the same wrapping, minimum font size and text areas as final output.
        _overlay(size, title, selling_points, price_text)


def _poster(background, destination, size, title, selling_points, price_text, photo=None):
    with Image.open(background) as source:
        image = ImageOps.fit(ImageOps.exif_transpose(source).convert("RGB"), size, method=Image.Resampling.LANCZOS)
    if photo:
        with Image.open(photo) as source:
            dish = ImageOps.fit(ImageOps.exif_transpose(source).convert("RGB"), (int(size[0] * .86), int(size[1] * .42)), method=Image.Resampling.LANCZOS)
        image.paste(dish, (int(size[0] * .07), int(size[1] * .26)))
    image = Image.alpha_composite(image.convert("RGBA"), _overlay(size, title, selling_points, price_text))
    image.convert("RGB").save(destination, "JPEG", quality=92, optimize=True)


def render_image(background, destination, cover, *, title, selling_points, price_text, photo=None):
    _poster(background, destination, (900, 1200), title, selling_points, price_text, photo)
    _poster(background, cover, (720, 1280), title, selling_points, price_text, photo)


def _video_frame_counts(sources):
    explicit = {index: round(source[2] * 30) for index, source in enumerate(sources) if len(source) > 2}
    variable = [index for index, source in enumerate(sources) if len(source) == 2]
    remaining = 600 - sum(explicit.values())
    if not variable or remaining < len(variable) or any(frames <= 0 for frames in explicit.values()):
        raise RuntimeError("视频必须包含真实素材")
    # Distribute only real-material frames. An AI shot's explicit 120 frames must
    # stay fixed regardless of its category position or division rounding.
    frames, extra = divmod(remaining, len(variable))
    variable_counts = {index: frames + (position < extra) for position, index in enumerate(variable)}
    return [explicit[index] if index in explicit else variable_counts[index] for index in range(len(sources))]


def render_video(sources, destination, cover, *, title, selling_points, price_text, threads=1):
    if not sources or not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("请提供素材并安装 FFmpeg 后再制作视频")
    destination, cover = Path(destination), Path(cover)
    threads = max(1, min(int(threads), 2))
    with tempfile.TemporaryDirectory(prefix="render-", dir=os.environ.get("RENDER_TMP_DIR") or None) as temporary:
        temp = Path(temporary)
        overlay = temp / "copy.png"
        _overlay((720, 1280), title, selling_points, price_text).save(overlay)
        cta = temp / "ending.png"
        ending = Image.new("RGBA", (720, 1280))
        ending_draw = ImageDraw.Draw(ending)
        ending_draw.rounded_rectangle((35, 720, 685, 855), radius=24, fill=(27, 65, 46, 235))
        _draw_block(ending_draw, "到店品尝 · 欢迎光临", (65, 755, 590, 70), max_size=38)
        ending.save(cta)
        frame_counts = _video_frame_counts(sources)
        segments = []
        elapsed_frames = 0
        for index, (source, frames) in enumerate(zip(sources, frame_counts)):
            path, kind = source[:2]
            segment = temp / f"segment-{index}.mp4"
            args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-max_alloc", "67108864",
                    "-threads", str(threads), "-filter_threads", "1", "-filter_complex_threads", "1", "-protocol_whitelist", "file"]
            if kind == "image":
                args += ["-loop", "1", "-framerate", "30"]
            else:
                args += ["-stream_loop", "-1"]
            args += ["-i", str(Path(path).resolve()), "-protocol_whitelist", "file", "-i", str(overlay)]
            filters = "[0:v]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,setsar=1,fps=30[v];[v][1:v]overlay=0:0:format=auto[copy]"
            cta_start = 540 - elapsed_frames
            if cta_start < frames:
                args += ["-protocol_whitelist", "file", "-i", str(cta)]
                filters += f";[copy][2:v]overlay=0:0:format=auto:enable='gte(n,{max(0, cta_start)})',format=yuv420p[out]"
            else:
                filters += ";[copy]format=yuv420p[out]"
            args += ["-filter_complex", filters,
                     "-map", "[out]", "-an", "-frames:v", str(frames), "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                     "-maxrate", "6M", "-bufsize", "12M", "-fs", "52428800",
                     "-threads", str(threads), "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(segment)]
            _run(args, timeout=240)
            segments.append(segment)
            elapsed_frames += frames
        concat = temp / "segments.txt"
        concat.write_text("".join("file '" + p.as_posix().replace("'", "'\\''") + "'\n" for p in segments), encoding="utf-8")
        _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-protocol_whitelist", "file", "-f", "concat", "-safe", "0",
              "-i", str(concat), "-an", "-c", "copy", "-movflags", "+faststart", str(destination)], timeout=60)
        _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-threads", "1", "-protocol_whitelist", "file", "-i", str(destination),
              "-frames:v", "1", "-threads", "1", str(cover)], timeout=30)
    info = probe_video(destination)
    if (info["width"], info["height"], info["codec"], info["audio"]) != (720, 1280, "h264", False) or abs(info["duration"] - 20) > .15:
        raise RuntimeError("视频输出未通过规格校验")
