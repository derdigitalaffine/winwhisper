"""Discovery-only gateway. No inference or user payloads accepted."""
import hashlib
import hmac
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


def load_hash(path):
    value = Path(path).read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[a-f0-9]{64}", value):
        raise ValueError("Invalid discovery hash")
    return value


class Gateway(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, token_hash):
        self.token_hash = token_hash
        super().__init__(address, Handler)

    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(10)
        return sock, address


class Handler(BaseHTTPRequestHandler):
    server_version = "WinWhisperGateway"
    sys_version = ""

    def log_message(self, *_):
        pass  # No paths, headers or payloads in logs.

    def reply(self, status, value):
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        if status == 401:
            self.send_header("WWW-Authenticate", "Bearer")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)
        self.close_connection = True

    def authorized(self):
        values = self.headers.get_all("Authorization", [])
        if len(values) != 1:
            return False
        scheme, _, token = values[0].partition(" ")
        return (scheme.lower() == "bearer" and
                bool(re.fullmatch(r"[A-Za-z0-9_-]{1,256}", token)) and
                hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(),
                                    self.server.token_hash))

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/health/live":
            return self.reply(200, {"status": "alive"})
        if path == "/health/ready":
            return self.reply(503, {"status": "not_ready", "reason": "workers_not_implemented"})
        if not self.authorized():
            return self.reply(401, {"code": "unauthorized"})
        if path == "/v1/capabilities":
            return self.reply(200, {"api_version": "1.0", "stage": "foundation",
                "inference_ready": False, "job_types": [],
                "configured_profile": os.environ.get("WW_PROFILE", "cpu"),
                "features": {"asr": False, "llm": False, "diarization": False, "live": False}})
        if path == "/v1/models":
            return self.reply(200, {"models": [], "inference_ready": False})
        return self.reply(404, {"code": "not_found"})

    do_HEAD = do_GET

    def do_POST(self):
        if not self.authorized():
            return self.reply(401, {"code": "unauthorized"})
        return self.reply(501, {"code": "inference_not_implemented"})

    do_PUT = do_PATCH = do_DELETE = do_POST


if __name__ == "__main__":
    with Gateway(("0.0.0.0", 8765), load_hash("/run/secrets/discovery_hash")) as server:
        print("Discovery gateway started; inference disabled.", flush=True)
        server.serve_forever()
