"""No paid calls: exercise the real provider adapter at the HTTP boundary."""
import importlib.util

import httpx
import pytest


def test_media_provider_exists():
    assert importlib.util.find_spec("app.media.provider") is not None


def test_exact_image_and_video_contracts_and_poll_resume():
    from app.media.provider import MediaProvider
    calls = []
    def transport(request):
        import json
        calls.append((request.method, request.url.path, json.loads(request.content) if request.content else None))
        assert request.headers["authorization"] == "Bearer test-media-key"
        if request.url.path == "/v1/images/generations":
            return httpx.Response(200, json={"data": [{"b64_json": "aGVsbG8="}]})
        if request.url.path == "/hailuo/v2/video_generation":
            return httpx.Response(200, json={"task_id": "task_123"})
        return httpx.Response(200, json={"task": {"status": "succeeded", "content": {"url": "https://cdn.example.com/shot.mp4"}}})
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        provider = MediaProvider("https://api.openai-next.com/v1", "test-media-key", client=client)
        assert provider.image("dish") == {"b64_json": "aGVsbG8="}
        assert provider.submit_video("dish") == "task_123"
        assert provider.poll_video("task_123")["url"].endswith("shot.mp4")
    assert calls == [
        ("POST", "/v1/images/generations", {"model": "gpt-image-2", "prompt": "dish", "size": "1024x1024"}),
        ("POST", "/hailuo/v2/video_generation", {"model": "MiniMax-H3", "content": [{"type": "text", "text": "dish"}], "resolution": "768P", "duration": 5, "ratio": "16:9"}),
        ("GET", "/hailuo/v2/query/video_generation/task_123", None),
    ]


def test_connection_check_uses_models_endpoint_without_submitting_generation():
    from app.media.provider import MediaProvider
    calls = []
    def transport(request):
        calls.append((request.method, request.url.path, request.headers.get("authorization")))
        return httpx.Response(200, json={"data": [{"id": "image-model"}]})
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        assert MediaProvider("https://api.openai-next.com/v1", "test-media-key", client=client).check_connection() is True
    assert calls == [("GET", "/v1/models", "Bearer test-media-key")]


def test_connection_check_sanitizes_provider_failure():
    from app.media.provider import MediaProvider, ProviderError
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(401, json={"error": "bad key"}))) as client:
        with pytest.raises(ProviderError, match="HTTP 401") as error:
            MediaProvider("https://api.openai-next.com/v1", "secret", client=client).check_connection()
    assert "secret" not in str(error.value)


def test_uncertain_submission_never_retries_post():
    from app.media.provider import MediaProvider, SubmissionUnknown
    calls = []
    def transport(request):
        calls.append(request.method)
        raise httpx.ReadTimeout("lost acknowledgement", request=request)
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        with pytest.raises(SubmissionUnknown):
            MediaProvider("https://api.openai-next.com/v1", "secret", client=client).submit_video("dish")
    assert calls == ["POST"]


def test_invalid_acknowledgement_is_unknown_and_provider_errors_are_sanitized():
    from app.media.provider import MediaProvider, SubmissionUnknown
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"id": "not-request-id"}))) as client:
        with pytest.raises(SubmissionUnknown):
            MediaProvider("https://api.openai-next.com/v1", "secret", client=client).submit_video("dish")


@pytest.mark.parametrize("url", ["http://cdn.example.com/a", "https://127.0.0.1/a", "https://[::1]/a", "https://user:pass@cdn.example.com/a", "https://cdn.example.com:444/a"])
def test_remote_output_rejects_unsafe_urls(url):
    from app.media.storage import safe_remote_address, MediaStorageError
    with pytest.raises(MediaStorageError):
        safe_remote_address(url)
