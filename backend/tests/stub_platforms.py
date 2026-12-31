"""TEST DOUBLE. Not OpenAI, Google or Anthropic, and not AI. It speaks their wire formats so that tests run
the real SDKs, and answers with the same simple parser as stub_lyzr.py."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .stub_lyzr import ANSWERS


class PlatformStub:
    def __init__(self):
        self.override, self.requests = {}, []
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def send(self, code, data, kind="application/json"):
                data = data if isinstance(data, bytes) else json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):  # is this key accepted, and may it use this model?
                sent = " ".join(self.headers.get(h, "") for h in ("Authorization", "x-goog-api-key", "x-api-key"))
                self.send((400 if "x-goog-api-key" in self.headers else 401) if "wrong" in sent else 404 if "missing" in self.path else 200, {})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                stub.requests.append((self.path, dict(self.headers), body))
                if self.path.endswith("/responses"):
                    system, msg = body["instructions"], body["input"]
                    msg = msg if isinstance(msg, str) else msg[0]["content"]
                    msg = msg if isinstance(msg, str) else msg[0]["text"]
                elif "generateContent" in self.path:
                    if "additional_properties" in str(body) or "additionalProperties" in str(body):  # as the real service does
                        return self.send(400, {"error": {"code": 400, "message": 'Unknown name "additional_properties"', "status": "INVALID_ARGUMENT"}})
                    system, msg = body["systemInstruction"]["parts"][0]["text"], body["contents"][0]["parts"][0]["text"]
                else:
                    system, msg = body["system"], body["messages"][0]["content"]
                key = next(k for k in ANSWERS if k in system.split("\n")[0])
                out = stub.override.get(key, ANSWERS[key])(msg)
                if isinstance(out, tuple):
                    return self.send(*out)
                text = out if isinstance(out, str) else json.dumps(out)
                if self.path.endswith("/responses"):
                    return self.send(200, {
                        "id": "resp_1", "object": "response", "created_at": 1, "status": "completed", "model": body["model"],
                        "parallel_tool_calls": False, "tool_choice": "auto", "tools": [], "error": None, "metadata": {},
                        "output": [{"id": "msg_1", "type": "message", "role": "assistant", "status": "completed",
                                    "content": [{"type": "output_text", "text": text, "annotations": []}]}],
                        "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2,
                                  "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 0}}})
                if "generateContent" in self.path:
                    return self.send(200, {"modelVersion": "stub-gemini", "candidates": [
                        {"index": 0, "finishReason": "STOP", "content": {"role": "model", "parts": [{"text": text}]}}]})
                events = [
                    {"type": "message_start", "message": {"id": "msg_1", "type": "message", "role": "assistant", "model": body["model"], "content": [],
                                                          "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}},
                    {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
                    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}},
                    {"type": "content_block_stop", "index": 0},
                    {"type": "message_delta", "delta": {"stop_reason": stub.override.get("stop", "end_turn"), "stop_sequence": None}, "usage": {"output_tokens": 1}},
                    {"type": "message_stop"}]
                self.send(200, "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode(), "text/event-stream")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
