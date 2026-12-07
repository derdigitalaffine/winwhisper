import hashlib
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from server.app import Gateway, load_hash


class GatewayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.token = "sample_test_token"
        cls.gateway = Gateway(("127.0.0.1", 0), hashlib.sha256(cls.token.encode()).hexdigest())
        cls.thread = threading.Thread(target=cls.gateway.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = "http://127.0.0.1:" + str(cls.gateway.server_port)

    @classmethod
    def tearDownClass(cls):
        cls.gateway.shutdown()
        cls.gateway.server_close()
        cls.thread.join(timeout=3)

    def request(self, route, token=None, method="GET"):
        headers = {} if token is None else {"Authorization": "Bearer " + token}
        req = urllib.request.Request(self.base + route, headers=headers, method=method)
        try:
            response = urllib.request.urlopen(req, timeout=3)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())

    def test_liveness(self):
        self.assertEqual(self.request("/health/live"), (200, {"status": "alive"}))

    def test_not_ready(self):
        self.assertEqual(self.request("/health/ready")[0], 503)

    def test_auth(self):
        for token in (None, "wrong", "x" * 257):
            self.assertEqual(self.request("/v1/capabilities", token)[0], 401)

    def test_capabilities(self):
        status, data = self.request("/v1/capabilities", self.token)
        self.assertEqual(status, 200)
        self.assertEqual(data["api_version"], "1.0")
        self.assertFalse(data["inference_ready"])

    def test_models(self):
        self.assertEqual(self.request("/v1/models", self.token)[1]["models"], [])

    def test_jobs_disabled(self):
        self.assertEqual(self.request("/v1/jobs", self.token, "POST")[0], 501)
        self.assertEqual(self.request("/v1/jobs", None, "POST")[0], 401)

    def test_unknown(self):
        self.assertEqual(self.request("/v1/unknown", self.token)[0], 404)

    def test_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "hash"
            p.write_text("invalid")
            with self.assertRaises(ValueError):
                load_hash(p)
            digest = hashlib.sha256(self.token.encode()).hexdigest()
            p.write_text(digest)
            self.assertEqual(load_hash(p), digest)

class JobApiTest(unittest.TestCase):
    def setUp(self):
        import time
        from server.jobs import Store
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        class FakeProvider:
            allowed = {"gemma4:e2b"}
            def models(self):
                return sorted(self.allowed)
            def generate(self, payload):
                return {"type": "llm", "model": payload["model"], "text": "synthetic result"}
        self.token = "sample_test_token"
        self.gateway = Gateway(("127.0.0.1", 0), hashlib.sha256(self.token.encode()).hexdigest(),
            Store(Path(self.temp.name) / "jobs.db"), FakeProvider())
        self.thread = threading.Thread(target=self.gateway.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:" + str(self.gateway.server_port)
        self.payload = {"type": "llm", "model": "gemma4:e2b", "text": "synthetic text"}

    def tearDown(self):
        self.gateway.shutdown()
        self.gateway.server_close()
        self.thread.join(3)

    def call(self, path, method="GET", body=None, key=None, auth=True):
        headers = {"Authorization": "Bearer " + self.token} if auth else {}
        if key:
            headers["Idempotency-Key"] = key
        if body is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, method=method, headers=headers,
            data=json.dumps(body).encode() if body is not None else None)
        try:
            response = urllib.request.urlopen(req, timeout=3)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())

    def test_api_roundtrip(self):
        import time
        self.assertEqual(self.call("/health/ready")[0], 200)
        self.assertEqual(self.call("/v1/models")[1]["models"][0]["id"], "gemma4:e2b")
        key = "test_request_12345678"
        code, job = self.call("/v1/jobs", "POST", self.payload, key)
        self.assertEqual(code, 202)
        route = "/v1/jobs/" + job["id"]
        self.assertEqual(self.call(route, auth=False)[0], 401)
        self.assertEqual(self.call("/v1/jobs", "POST", self.payload, key)[1]["id"], job["id"])
        self.assertEqual(self.call("/v1/jobs", "POST", dict(self.payload, text="different"), key)[0], 409)
        deadline = time.monotonic() + 3
        while self.call(route)[1]["state"] != "succeeded" and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.call(route + "/result")[1]["text"], "synthetic result")
        self.assertEqual(self.call(route, "DELETE")[0], 200)
        self.assertEqual(self.call(route)[0], 404)

    def test_validation(self):
        key = "test_request_12345678"
        self.assertEqual(self.call("/v1/jobs", "POST", self.payload)[0], 400)
        self.assertEqual(self.call("/v1/jobs", "POST", dict(self.payload, model="other"), key)[0], 400)
        self.assertEqual(self.call("/v1/jobs", "POST", dict(self.payload, text="\ud800"), key)[0], 400)
        self.assertEqual(self.call("/v1/jobs", "POST", dict(self.payload, url="http://bad"), key)[0], 400)

class AsrApiTest(JobApiTest):
    def setUp(self):
        super().setUp()
        class FakeAsr:
            def models(self):
                return ["small"]
            def generate(self, job, payload, audio, cancelled):
                assert audio.is_file()
                return {"type": "asr", "model": payload["model"], "segments": []}
        self.gateway.asr = FakeAsr()
        self.gateway.worker.asr = self.gateway.asr

    def test_audio_api(self):
        import time
        from server.test_asr import wav
        raw = wav()
        headers = {"Authorization": "Bearer " + self.token,
                   "Content-Type": "audio/wav", "X-WW-Model": "small",
                   "X-WW-Language": "de", "X-WW-SHA256": hashlib.sha256(raw).hexdigest(),
                   "Idempotency-Key": "audio_request_12345678"}
        def send_audio(headers):
            req = urllib.request.Request(self.base + "/v1/jobs/asr", data=raw,
                                         headers=headers, method="POST")
            try:
                response = urllib.request.urlopen(req, timeout=3)
            except urllib.error.HTTPError as error:
                response = error
            with response:
                return response.status, json.loads(response.read())
        self.assertEqual(send_audio(dict(headers, **{"X-WW-SHA256": "0"*64}))[0], 400)
        code, job = send_audio(headers)
        self.assertEqual(code, 202)
        self.assertEqual(job["type"], "asr")
        self.assertEqual(send_audio(headers)[1]["id"], job["id"])
        route = "/v1/jobs/" + job["id"]
        deadline = time.monotonic() + 3
        while self.call(route)[1]["state"] != "succeeded" and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.call(route + "/result")[1]["type"], "asr")
        self.assertEqual(self.call(route, "DELETE")[0], 200)
