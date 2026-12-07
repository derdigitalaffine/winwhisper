import hashlib
import json
import sys
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "container"))
from whisperx_studio.remote_asr import RemoteASR, endpoint, SCOPES


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, body):
        raw = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/v1/me":
            return self.reply({"scopes": list(SCOPES)})
        if self.path == "/v1/capabilities":
            return self.reply({"api_version": "1.0", "features": {"asr": True}})
        if self.path == "/v1/models":
            return self.reply({"models": [{"type": "asr", "id": "small"}]})
        if self.path.endswith("/result"):
            return self.reply({"type": "asr", "model": "small", "segments": []})
        return self.reply({"state": "succeeded"})

    def do_POST(self):
        if self.path == "/v1/jobs/asr":
            self.server.raw = self.rfile.read(int(self.headers["Content-Length"]))
            self.server.digest = self.headers["X-WW-SHA256"]
            self.server.auth = self.headers["Authorization"]
            return self.reply({"id": "a" * 32})
        return self.reply({"state": "cancelled"})

    def do_DELETE(self):
        self.server.deleted = True
        self.reply({"deleted": True})


class RemoteTest(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.wav"
            with wave.open(str(path), "wb") as w:
                w.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                w.writeframes(b"\0\0" * 160)
            with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    client = RemoteASR("http://127.0.0.1:" + str(server.server_port), "test_token")
                    result = client.transcribe(path, "small", "de", threading.Event(), lambda _: None)
                    self.assertEqual(result["segments"], [])
                    self.assertEqual(server.raw, path.read_bytes())
                    self.assertEqual(server.digest, hashlib.sha256(server.raw).hexdigest())
                    self.assertEqual(server.auth, "Bearer test_token")
                    self.assertTrue(server.deleted)
                    server.deleted = False
                    def fail_commit(_):
                        raise RuntimeError("local storage error")
                    with self.assertRaisesRegex(RuntimeError, "local storage"):
                        client.transcribe(path, "small", "de", threading.Event(), lambda _: None,
                                          commit=fail_commit)
                    self.assertFalse(server.deleted)
                finally:
                    server.shutdown()
                    thread.join(3)

    def test_origin(self):
        for url in ("http://192.168.1.1", "https://u:p@host", "https://host/path", "https://host?q=x"):
            with self.assertRaises(ValueError):
                endpoint(url)

    def test_cancel_before_network(self):
        event = threading.Event()
        event.set()
        with self.assertRaises(InterruptedError):
            RemoteASR("https://example.invalid", "test_token").transcribe(None, "small", "de", event, lambda _: None)


if __name__ == "__main__":
    unittest.main()
