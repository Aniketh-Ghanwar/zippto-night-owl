"""
Local OpenAI-compatible chat-completions shim for TESTING the Zippto dashboard.

POST /v1/chat/completions -> forwards the system + user message to the z-ai
CLI (GLM model) and returns the answer in OpenAI response format. This lets
the project's own llm_ask.generate_sql() (plain requests.post) run against a
REAL LLM without any code change - exactly like a configured OpenAI/Groq key.

Usage:  python3 llm_shim.py [port]     (default 8622)
Client: LLM_API_KEY=<anything>  LLM_BASE_URL=http://127.0.0.1:8622/v1
"""
import json
import os
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def zai_chat(system: str, user: str, timeout: int = 150) -> str:
    """Call the z-ai CLI (real GLM chat model) and return the answer text."""
    fd, out = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    try:
        proc = subprocess.run(
            ["z-ai", "chat", "--prompt", user, "--system", system, "-o", out],
            capture_output=True, timeout=timeout, check=False, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"z-ai CLI failed: {proc.stderr.strip()[:300]}")
        with open(out) as f:
            data = json.load(f)
        return data["choices"][0]["message"]["content"]
    finally:
        if os.path.exists(out):
            os.unlink(out)


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, payload: dict):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.rstrip("/").endswith("health"):
            self._send(200, {"status": "ok"})
        else:
            self._send(404, {"error": "use POST /v1/chat/completions"})

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length) or b"{}")
            msgs = body.get("messages", [])
            system = next((m["content"] for m in msgs if m.get("role") == "system"),
                          "You are a helpful assistant.")
            user = next((m["content"] for m in reversed(msgs)
                         if m.get("role") == "user"), "")
            if not user:
                raise ValueError("no user message in request")
            content = zai_chat(system, user)
            self._send(200, {
                "id": "shim-001", "object": "chat.completion", "created": 0,
                "model": body.get("model", "glm-4-plus"),
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": content}}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            })
        except Exception as e:  # noqa: BLE001 - return the error to the caller
            self._send(500, {"error": {"message": f"shim failure: {e}",
                                       "type": "shim_error"}})

    def log_message(self, *args):  # silence per-request logging
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8622
    print(f"OpenAI-compatible shim (real GLM via z-ai CLI) on "
          f"http://127.0.0.1:{port}/v1 - Ctrl+C to stop", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
