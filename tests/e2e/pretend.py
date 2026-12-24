"""A pretend Anthropic. It answers like the real one, writes down what it was sent, and never costs anything."""

from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

GOOD = "sk-ant-pretend-key-that-works"
USAGE = {"input_tokens": 1000, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "output_tokens": 200}


class Pretend:
    def __init__(self) -> None:
        self.seen: list[dict] = []
        self.answer = self.script                             # what to say: a text, or a list of blocks
        me = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def _note(self, body: dict) -> bool:
                me.seen.append({"path": self.path, "key": self.headers.get("x-api-key"), "login": self.headers.get("authorization"),
                                "model": body.get("model"), "body": body})
                return self.headers.get("x-api-key") == GOOD

            def _json(self, code: int, data: dict) -> None:
                raw = json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_HEAD(self) -> None:
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self) -> None:
                if self._note({}):
                    self._json(200, {"data": [], "has_more": False})
                else:
                    self._json(401, {"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}})

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                if not self._note(body):
                    return self._json(401, {"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}})
                if "count_tokens" in self.path:
                    return self._json(200, {"input_tokens": 1000})
                if not self.path.startswith("/v1/messages"):
                    return self._json(404, {"type": "error", "error": {"type": "not_found_error", "message": "nothing here"}})
                said = me.answer(body)
                if isinstance(said, tuple):
                    return self._json(*said)
                blocks = [{"type": "text", "text": said}] if isinstance(said, str) else said
                stop = "tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn"
                message = {"id": f"msg_{len(me.seen)}", "type": "message", "role": "assistant", "model": body.get("model"), "content": blocks,
                           "stop_reason": stop, "stop_sequence": None, "usage": USAGE}
                if not body.get("stream"):
                    return self._json(200, message)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                self.event("message_start", message={**message, "content": [], "stop_reason": None, "usage": {**USAGE, "output_tokens": 1}})
                for i, b in enumerate(blocks):
                    if b["type"] == "text":
                        self.event("content_block_start", index=i, content_block={"type": "text", "text": ""})
                        for part in re.findall(r"\S+\s*", b["text"]):
                            self.event("content_block_delta", index=i, delta={"type": "text_delta", "text": part})
                    else:
                        self.event("content_block_start", index=i, content_block={**b, "input": {}})
                        self.event("content_block_delta", index=i, delta={"type": "input_json_delta", "partial_json": json.dumps(b["input"])})
                    self.event("content_block_stop", index=i)
                self.event("message_delta", delta={"stop_reason": stop, "stop_sequence": None}, usage={"output_tokens": USAGE["output_tokens"]})
                self.event("message_stop")
                self.close_connection = True

            def event(self, kind: str, **data) -> None:
                self.wfile.write(f"event: {kind}\ndata: {json.dumps({'type': kind, **data})}\n\n".encode())
                self.wfile.flush()

            def log_message(self, *_) -> None: ...

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def script(self, body: dict):
        return "Ave! Everything works."

    def close(self) -> None:
        self.server.shutdown()
