import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from time import sleep, monotonic

import pytest

from app.chat.provider import ProviderError, complete, request_payload


def test_request_payload_allows_model_to_finish_without_a_tool_call():
    payload = request_payload("test", [], [{"type": "function"}], "non_reasoning")

    assert payload["tool_choice"] == "auto"


def test_complete_enforces_one_deadline_across_a_slow_stream():
    body = json.dumps({"choices": [{"message": {"content": "ok", "tool_calls": []}}]}).encode()

    class DripHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                for offset in range(0, len(body), 8):
                    self.wfile.write(body[offset:offset + 8])
                    self.wfile.flush()
                    sleep(0.025)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), DripHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    started = monotonic()
    try:
        with pytest.raises(ProviderError, match="10秒"):
            complete({"base_url": f"http://127.0.0.1:{server.server_port}/v1", "model": "test",
                      "thinking_mode": "non_reasoning"}, "key", [], [], timeout=0.06)
        assert monotonic() - started < 0.5
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=1)
