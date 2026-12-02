"""OpenAI-compatible structured tool provider and model-config safety checks."""
import asyncio
from ipaddress import ip_address
import socket
from urllib.parse import urlsplit

import httpx
from cryptography.fernet import Fernet, InvalidToken


class ProviderError(RuntimeError):
    pass


def validate_base_url(value):
    try:
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or parsed.fragment or parsed.query):
            return False
        host = parsed.hostname.lower()
        if host in {"localhost", "localhost.localdomain"} or host.endswith((".local", ".internal", ".localhost")):
            return False
        addresses = {item[4][0] for item in socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)}
        if not addresses:
            return False
        return all(not (ip_address(address).is_private or ip_address(address).is_loopback or
                        ip_address(address).is_link_local or ip_address(address).is_reserved or
                        ip_address(address).is_multicast or ip_address(address).is_unspecified)
                   for address in addresses)
    except (ValueError, OSError):
        return False


def _fernet(settings):
    raw = settings.model_config_encryption_key
    if not raw:
        raise ProviderError("MODEL_CONFIG_ENCRYPTION_KEY 未配置")
    try:
        return Fernet(raw.get_secret_value().encode())
    except (ValueError, TypeError) as exc:
        raise ProviderError("MODEL_CONFIG_ENCRYPTION_KEY 格式无效") from exc


def encrypt_key(settings, value):
    return _fernet(settings).encrypt(value.encode()).decode()


def decrypt_key(settings, ciphertext):
    try:
        return _fernet(settings).decrypt(ciphertext.encode()).decode()
    except (InvalidToken, ValueError) as exc:
        raise ProviderError("模型凭据无法解密，请检查加密主密钥") from exc


def request_payload(model, messages, tools, thinking_mode):
    body = {"model": model, "messages": messages, "tools": tools, "tool_choice": "auto", "max_tokens": 2000}
    if thinking_mode == "enable_thinking_false":
        body["enable_thinking"] = False
    elif thinking_mode == "reasoning_effort_none":
        body["reasoning_effort"] = "none"
    return body


async def _post_json(url, headers, body, timeout):
    """Apply one absolute deadline to connecting, receiving, and decoding the response."""
    async with asyncio.timeout(timeout):
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=min(timeout, 3.0))) as client:
            response = await client.post(url, headers=headers, json=body)
            response.raise_for_status()
            return response.json()


def complete(config, api_key, messages, tools, *, timeout=10):
    if timeout <= 0:
        raise ProviderError("模型请求预算已用尽")
    url = config["base_url"].rstrip("/") + "/chat/completions"
    body = request_payload(config["model"], messages, tools, config["thinking_mode"])
    try:
        payload = asyncio.run(_post_json(url, {"Authorization": f"Bearer {api_key}"}, body, timeout))
    except (httpx.HTTPError, ValueError, TimeoutError) as exc:
        raise ProviderError("模型服务连接失败或未在10秒内返回完整响应") from exc
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ProviderError("模型返回内容不符合工具调用协议")
    message = choices[0].get("message")
    if not isinstance(message, dict) or (not isinstance(message.get("content"), (str, type(None)))
            or not isinstance(message.get("tool_calls", []), list)):
        raise ProviderError("模型返回内容不符合工具调用协议")
    return payload, message


def verify_provider(config, api_key):
    """Perform a real completion with a forced tool call; never infer support from HTTP 200."""
    import json
    tool = [{"type": "function", "function": {"name": "capability_probe", "description": "Return the fixed string ok", "parameters": {"type": "object", "properties": {"value": {"type": "string"}}, "required": ["value"], "additionalProperties": False}}}]
    body = request_payload(config["model"], [{"role": "user", "content": "Call capability_probe with value ok."}], tool, config["thinking_mode"])
    body["tool_choice"] = {"type": "function", "function": {"name": "capability_probe"}}
    url = config["base_url"].rstrip("/") + "/chat/completions"
    try:
        payload = asyncio.run(_post_json(url, {"Authorization": f"Bearer {api_key}"}, body, 10))
    except (httpx.HTTPError, ValueError, TimeoutError) as exc:
        raise ProviderError("模型连接或工具调用测试失败") from exc
    choices = payload.get("choices")
    calls = choices[0].get("message", {}).get("tool_calls", []) if isinstance(choices, list) and choices else []
    if not calls:
        raise ProviderError("连接成功，但供应商没有完成强制工具调用")
    function = calls[0].get("function", {})
    try:
        args = json.loads(function.get("arguments", "{}"))
    except (TypeError, ValueError) as exc:
        raise ProviderError("供应商返回不完整或无效的工具参数") from exc
    if function.get("name") != "capability_probe" or args.get("value") != "ok":
        raise ProviderError("供应商工具调用结果不符合测试协议")
    thinking_off = config["thinking_mode"] in {"enable_thinking_false", "reasoning_effort_none"}
    if config["thinking_mode"] == "non_reasoning":
        parsed = urlsplit(config["base_url"])
        model = config["model"].lower()
        thinking_off = (parsed.hostname == "api.openai.com" and model in {
            "gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini", "gpt-4.1-nano"})
    return {"connection": True, "tools": True, "thinking_off": thinking_off,
            "verified": thinking_off}, payload.get("usage") or {}
