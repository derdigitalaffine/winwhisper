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
