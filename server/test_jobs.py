import tempfile
import threading
import time
import unittest
from pathlib import Path
from server.jobs import Store, JobError, MAX_ACTIVE, TTL_SECONDS
from server.llm import validate, Worker


class QueueTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "jobs.db"
        self.now = 100.0
        self.store = Store(self.path, clock=lambda: self.now)
        self.payload = {"type": "llm", "model": "gemma4:e2b", "text": "synthetic test"}

    def submit(self, key="key"):
        return self.store.submit(self.payload, key)[0]["id"]

    def test_idempotency(self):
        job = self.submit()
        self.assertEqual(self.submit(), job)
        with self.assertRaises(JobError) as ctx:
            self.store.submit(dict(self.payload, text="changed"), "key")
        self.assertEqual(ctx.exception.status, 409)

    def test_claim_and_result(self):
        job = self.submit()
        self.assertEqual(self.store.claim(), (job, self.payload))
        self.assertIsNone(self.store.claim())
        self.store.finish(job, result={"text": "result"})
        self.assertEqual(self.store.result(job), {"text": "result"})
        with self.store.transaction() as db:
            self.assertIsNone(db.execute("SELECT payload FROM jobs").fetchone()[0])

    def test_cancel_queued(self):
        job = self.submit()
        self.assertEqual(self.store.cancel(job)["state"], "cancelled")
        self.assertIsNone(self.store.claim())

    def test_cancel_running(self):
        job = self.submit()
        self.store.claim()
        self.assertEqual(self.store.cancel(job)["state"], "cancelling")
        self.assertIsNone(self.store.claim())
        self.store.finish(job, result={"text": "discard"})
        self.assertEqual(self.store.status(job)["state"], "cancelled")
        with self.assertRaises(JobError):
            self.store.result(job)

    def test_recovery(self):
        running = self.submit("running")
        self.store.claim()
        queued = self.submit("queued")
        reopened = Store(self.path, clock=lambda: self.now)
        self.assertEqual(reopened.status(running)["error"], "worker_interrupted")
        self.assertEqual(reopened.claim()[0], queued)

    def test_ttl_and_delete(self):
        job = self.submit()
        self.store.cancel(job)
        self.now += TTL_SECONDS
        with self.assertRaises(JobError):
            self.store.status(job)
        job = self.submit()
        with self.assertRaises(JobError):
            self.store.delete(job)
        self.store.cancel(job)
        self.store.delete(job)
        with self.assertRaises(JobError):
            self.store.status(job)

    def test_queue_limit(self):
        for i in range(MAX_ACTIVE):
            self.submit(str(i))
        with self.assertRaises(JobError) as ctx:
            self.submit("overflow")
        self.assertEqual(ctx.exception.status, 429)

    def test_payload_validation(self):
        self.assertEqual(validate(self.payload), self.payload)
        for payload in ({}, dict(self.payload, url="http://example.test"),
                        dict(self.payload, model="model:cloud"),
                        dict(self.payload, text="x" * 24001),
                        dict(self.payload, type="asr")):
            with self.assertRaises(JobError):
                validate(payload)

    def test_worker(self):
        class Fake:
            def generate(self, payload):
                return {"text": "ok"}
        job = self.submit()
        worker = Worker(self.store, Fake())
        worker.thread.start()
        try:
            deadline = time.monotonic() + 3
            while self.store.status(job)["state"] != "succeeded" and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertEqual(self.store.result(job), {"text": "ok"})
        finally:
            worker.stop.set()
            worker.thread.join(3)
