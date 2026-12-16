"""A scripted stand-in for the Ollama HTTP API, used by tests and demos.

Each entry in `script` is the next reply to /api/chat: a dict with optional
"content", "thinking" and "tool_calls", or {"error": "..."} / {"http_error": (code, text)}.
Replies stream word by word; `delay` seconds pass between chunks.
"""

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeOllama:
    """Run the fake server on a free localhost port."""

    def __init__(self, script=(), models=("fake-model:latest",), delay=0.0):
        self.script = list(script)
        self.models = list(models)
        self.delay = delay
        self.requests = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send_json(self, code, data):
                body = json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/api/tags":
                    self._send_json(200, {"models": [{"name": m} for m in owner.models]})
                elif self.path == "/api/version":
                    self._send_json(200, {"version": "0.0.0-fake"})
                else:
                    self._send_json(404, {"error": "not found"})

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                request = json.loads(self.rfile.read(length))
                owner.requests.append(request)
                reply = owner.script.pop(0) if owner.script else {"content": "(script exhausted)"}
                if "http_error" in reply:
                    code, text = reply["http_error"]
                    self._send_json(code, {"error": text})
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                try:
                    if "error" in reply:
                        self._chunk({"error": reply["error"]})
                        return
                    for word in _pieces(reply.get("thinking", "")):
                        self._chunk({"message": {"role": "assistant", "content": "", "thinking": word}, "done": False})
                    for word in _pieces(reply.get("content", "")):
                        self._chunk({"message": {"role": "assistant", "content": word}, "done": False})
                    if reply.get("tool_calls"):
                        calls = [{"function": {"name": n, "arguments": a}} for n, a in reply["tool_calls"]]
                        self._chunk({"message": {"role": "assistant", "content": "", "tool_calls": calls}, "done": False})
                    if reply.get("truncate"):
                        return  # close without a done chunk
                    self._chunk({"message": {"role": "assistant", "content": ""}, "done": True,
                                 "eval_count": 10, "eval_duration": 1_000_000_000})
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def _chunk(self, data):
                if owner.delay:
                    time.sleep(owner.delay)
                self.wfile.write((json.dumps(data) + "\n").encode())
                self.wfile.flush()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


def _pieces(text):
    return re.findall(r"\S+\s*|\s+", text or "")
