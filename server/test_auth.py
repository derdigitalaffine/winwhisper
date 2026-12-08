import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from server.auth import Auth, SCOPES, manage
from server.jobs import Store, JobError
from server.test_gateway import JobApiTest


class CredentialTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "keys.json"
        self.path.write_text('{"version":1,"keys":[]}')
        self.auth = Auth(hashlib.sha256(b"local_test").hexdigest(), self.path)

    def test_issue_rotation_revocation(self):
        issued = manage(self.path, "issue", "office", ["models:read"])
        self.assertNotIn(issued["token"], self.path.read_text())
        principal = self.auth.authenticate(issued["token"])
        self.assertEqual(principal.scopes, {"models:read"})
        rotated = manage(self.path, "rotate", key_id=issued["id"])
        self.assertIsNone(self.auth.authenticate(issued["token"]))
        self.assertEqual(self.auth.authenticate(rotated["token"]).owner, principal.owner)
        manage(self.path, "revoke", key_id=rotated["id"])
        self.assertIsNone(self.auth.authenticate(rotated["token"]))
        self.assertNotIn("sha256", json.dumps(manage(self.path, "list")))

    def test_expiry(self):
        key = manage(self.path, "issue", "office", list(SCOPES))
        auth = Auth("0"*64, self.path, clock=lambda: key["expires_at"])
        self.assertIsNone(auth.authenticate(key["token"]))

    def test_owner_isolation_and_idempotency(self):
        store = Store(Path(self.temp.name) / "jobs.db")
        payload = {"type": "llm", "model": "small", "text": "test"}
        a, _ = store.submit(payload, "same", owner="a")
        b, _ = store.submit(payload, "same", owner="b")
        self.assertNotEqual(a["id"], b["id"])
        for method in (store.status, store.result, store.cancel, store.delete):
            with self.assertRaises(JobError) as ctx:
                method(a["id"], owner="b")
            self.assertEqual(ctx.exception.status, 404)


class AuthApiTest(JobApiTest):
    def test_individual_http_access(self):
        path = Path(self.temp.name) / "keys.json"
        path.write_text('{"version":1,"keys":[]}')
        self.gateway.auth.registry = path
        a = manage(path, "issue", "office-a", list(SCOPES))
        b = manage(path, "issue", "office-b", list(SCOPES))
        read = manage(path, "issue", "read-only", ["models:read"])
        key = "test_request_12345678"
        self.token = a["token"]
        _, job = self.call("/v1/jobs", "POST", self.payload, key)
        route = "/v1/jobs/" + job["id"]
        self.token = b["token"]
        for method, suffix in (("GET", ""), ("GET", "/result"), ("POST", "/cancel"), ("DELETE", "")):
            self.assertEqual(self.call(route + suffix, method)[0], 404)
        self.assertNotEqual(self.call("/v1/jobs", "POST", self.payload, key)[1]["id"], job["id"])
        self.token = read["token"]
        self.assertEqual(self.call("/v1/models")[0], 200)
        self.assertEqual(self.call("/v1/jobs", "POST", self.payload, key)[0], 403)
        self.assertEqual(self.call(route)[0], 403)
        self.token = a["token"]
        manage(path, "revoke", key_id=a["id"])
        self.assertEqual(self.call(route)[0], 401)

class RegistryFailureTest(unittest.TestCase):
    def test_bad_registry_fails_closed(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "keys.json"
            path.write_text("invalid json")
            auth = Auth(hashlib.sha256(b"local_test").hexdigest(), path)
            with self.assertRaises(ValueError):
                auth.authenticate("local_test")
