import asyncio
import importlib.util
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
import tempfile
from urllib.parse import urlsplit
import wave

import httpx

from ..chat.provider import validate_base_url


class MerchantAIError(RuntimeError):
    pass


@dataclass(frozen=True)
class Endpoint:
    base_url: str
    model: str
    api_key: str = field(repr=False)
    backend: str = "compatible"
    version: int = 0

    @property
    def snapshot(self):
        return {"base_url": self.base_url, "model": self.model, "backend": self.backend, "version": self.version}


def _local_vision(settings):
    url = str(getattr(settings, "merchant_local_vision_url", None) or "").rstrip("/")
    model = str(getattr(settings, "merchant_local_vision_model", None) or "")
    parsed = urlsplit(url)
    valid = bool(model and parsed.scheme in {"http", "https"} and parsed.hostname and not (
        parsed.username or parsed.password or parsed.query or parsed.fragment))
    return url if valid else "", model


def local_availability(settings):
    url, vision_model = _local_vision(settings)
    path = Path(getattr(settings, "merchant_local_asr_model_path", None) or "/__not_installed__")
    whisper_ready = bool(importlib.util.find_spec("faster_whisper") and path.is_dir()
                         and (path / "model.bin").is_file() and (path / "config.json").is_file())
    return {
        "local_vision": {"available": bool(url), "model": vision_model if url else ""},
        "local_whisper": {"available": whisper_ready, "model": path.name if whisper_ready else ""},
    }


def local_endpoint(settings, backend, version):
    availability = local_availability(settings)
    if backend not in availability or not availability[backend]["available"]:
        raise MerchantAIError("当前环境尚未安装所选开源服务，请联系部署人员配置后再启用")
    if backend == "local_vision":
        url, model = _local_vision(settings)
        return Endpoint(url, model, "", backend, version)
    return Endpoint("", str(settings.merchant_local_asr_model_path), "", backend, version)


async def _response_async(endpoint, path, *, timeout, body=None, data=None, files=None):
    if endpoint.backend == "compatible" and not validate_base_url(endpoint.base_url):
        raise MerchantAIError("模型地址不可用，必须使用公网 HTTPS 地址")
    headers = {"Authorization": f"Bearer {endpoint.api_key}"} if endpoint.api_key else {}
    try:
        async with asyncio.timeout(timeout):
            async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=min(timeout, 10)), follow_redirects=False,
                                        trust_env=False) as client:
                async with client.stream("POST", endpoint.base_url.rstrip("/") + path, headers=headers,
                                         json=body, data=data, files=files) as response:
                    response.raise_for_status()
                    chunks, count = [], 0
                    async for chunk in response.aiter_bytes():
                        count += len(chunk)
                        if count > 2 * 1024 * 1024:
                            raise MerchantAIError("模型响应超过限制，请缩短素材或降低返回长度")
                        chunks.append(chunk)
                    value = json.loads(b"".join(chunks))
    except (httpx.HTTPError, ValueError, OSError, TimeoutError, RecursionError):
        raise MerchantAIError("模型调用失败，请检查模型名称、余额、服务地址和密钥后重试") from None
    if not isinstance(value, dict):
        raise MerchantAIError("模型返回格式不正确，请更换兼容该能力的模型")
    return value


def _response(endpoint, path, **kwargs):
    return asyncio.run(_response_async(endpoint, path, **kwargs))


def chat_json(endpoint, messages, timeout=60):
    if endpoint.backend == "local_whisper":
        raise MerchantAIError("语音模型不能用于文字或画面分析")
    body = {
        "model": endpoint.model, "messages": messages, "max_tokens": 3000,
        "response_format": {"type": "json_object"},
    }
    if urlsplit(endpoint.base_url).hostname == "api.deepseek.com":
        body["thinking"] = {"type": "disabled"}
    payload = _response(endpoint, "/chat/completions", timeout=timeout, body=body)
    try:
        content = payload["choices"][0]["message"]["content"]
        if not isinstance(content, str) or len(content) > 100_000:
            raise ValueError()
        content = content.strip()
        if content.startswith("```json") and content.endswith("```"):
            content = content[7:-3].strip()
        elif content.startswith("```") and content.endswith("```"):
            content = content[3:-3].strip()
        result = json.loads(content)
        if not isinstance(result, dict):
            raise ValueError()
        return result
    except (KeyError, IndexError, TypeError, ValueError, RecursionError):
        raise MerchantAIError("模型未返回有效 JSON，请选择支持结构化输出的模型") from None


def _normalise_transcript(payload):
    text = payload.get("text", "")
    if not isinstance(text, str) or len(text) > 50_000:
        raise MerchantAIError("语音返回文本无效或过长")
    segments = payload.get("segments", [])
    if not isinstance(segments, list) or len(segments) > 2000:
        raise MerchantAIError("语音时间轴格式无效")
    result, previous = [], 0.0
    for item in segments:
        try:
            start, end = float(item["start"]), float(item["end"])
            line = item["text"]
            if (not math.isfinite(start + end) or start < 0 or end <= start or end > 3600
                    or start < previous - 0.05 or not isinstance(line, str) or len(line) > 500):
                raise ValueError()
        except (KeyError, TypeError, ValueError):
            raise MerchantAIError("语音模型返回无效字幕时间轴") from None
        result.append({"start": round(start, 3), "end": round(end, 3), "text": line.strip()})
        previous = start
    return {"text": text.strip(), "segments": result, "has_timestamps": bool(result)}


def transcribe(endpoint, path, timeout=90):
    path = Path(path)
    if not path.is_file() or path.stat().st_size > 25 * 1024 * 1024:
        raise MerchantAIError("语音素材不存在或超过 25MB，请分段后重试")
    if endpoint.backend == "local_whisper":
        try:
            from faster_whisper import WhisperModel
            model = WhisperModel(endpoint.model, device="cpu", compute_type="int8", local_files_only=True, cpu_threads=2)
            segments, _ = model.transcribe(str(path), language="zh", vad_filter=True)
            result = [{"start": item.start, "end": item.end, "text": item.text} for item in segments]
            return _normalise_transcript({"text": "".join(item["text"] for item in result), "segments": result})
        except MerchantAIError:
            raise
        except Exception:
            raise MerchantAIError("本地语音识别失败，请检查已安装模型和服务器资源") from None
    if endpoint.backend != "compatible":
        raise MerchantAIError("当前服务不支持语音识别")
    with path.open("rb") as source:
        payload = _response(endpoint, "/audio/transcriptions", timeout=timeout,
            data={"model": endpoint.model, "response_format": "verbose_json", "timestamp_granularities[]": "segment"},
            files={"file": (path.name, source, "audio/wav")})
    return _normalise_transcript(payload)


def test_endpoint(endpoint, capability):
    if capability == "asr":
        with tempfile.TemporaryDirectory(prefix="model-test-") as temp:
            path = Path(temp) / "silence.wav"
            with wave.open(str(path), "wb") as output:
                output.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                output.writeframes(b"\0\0" * 8000)
            transcribe(endpoint, path)
        return "语音接口已接受测试音频"
    content = 'Return JSON {"ok":true}.'
    if capability == "vision":
        import base64
        from io import BytesIO
        from PIL import Image
        output = BytesIO()
        Image.new("RGB", (32, 32), "red").save(output, "PNG")
        content = [{"type": "text", "text": 'Identify the color of this image. Return JSON {"color":"red"}.'},
                   {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(output.getvalue()).decode()}}]
    value = chat_json(endpoint, [{"role": "user", "content": content}], timeout=30)
    valid = value.get("color") == "red" if capability == "vision" else value.get("ok") is True
    if not valid:
        raise MerchantAIError("接口可连接，但没有通过所选能力测试，请检查模型是否支持")
    return "画面理解测试通过" if capability == "vision" else "文字模型测试通过"
