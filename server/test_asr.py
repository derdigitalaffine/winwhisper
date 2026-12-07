import hashlib
import io
import struct
import tempfile
import unittest
from pathlib import Path
from server.asr import receive_audio, normalize, validate_header
from server.jobs import Store, JobError


def wav(samples=b"\x00\x00" * 160):
    return struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36+len(samples), b"WAVE",
                       b"fmt ", 16, 1, 1, 16000, 32000, 2, 16, b"data", len(samples)) + samples


class AudioTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "jobs.db")
        self.raw = wav()
        self.digest = hashlib.sha256(self.raw).hexdigest()

    def upload(self, raw=None, digest=None):
        raw = self.raw if raw is None else raw
        return receive_audio(io.BytesIO(raw), len(raw), digest or self.digest, self.store)

    def test_submit_cleanup_and_idempotency(self):
        payload = {"type": "asr", "model": "small", "language": "de", "sha256": self.digest}
        temp = self.upload()
        job, created = self.store.submit(payload, "audio-key", audio=temp)
        self.assertTrue(created)
        self.assertEqual(job["type"], "asr")
        self.assertFalse(temp.exists())
        self.assertEqual(self.store.audio_path(job["id"]).read_bytes(), self.raw)
        duplicate = self.upload()
        same, created = self.store.submit(payload, "audio-key", audio=duplicate)
        self.assertFalse(created)
        self.assertEqual(same["id"], job["id"])
        duplicate.unlink()
        self.store.claim()
        self.store.finish(job["id"], result={"segments": []})
        self.store.cleanup_audio()
        self.assertFalse(self.store.audio_path(job["id"]).exists())

    def test_invalid_upload_cleanup(self):
        for raw, digest in [(self.raw, "0"*64), (b"x"*len(self.raw), self.digest),
                            (self.raw[:-1], self.digest)]:
            with self.assertRaises(JobError):
                self.upload(raw, digest)
            self.assertEqual(list(self.store.audio_dir.iterdir()), [])

    def test_cancel_and_restart_cleanup(self):
        payload = {"type": "asr", "model": "small", "language": "auto", "sha256": self.digest}
        job, _ = self.store.submit(payload, "audio-key", audio=self.upload())
        self.store.cancel(job["id"])
        reopened = Store(self.store.path)
        self.assertFalse(reopened.audio_path(job["id"]).exists())

    def test_normalize(self):
        data = {"segments": [{"start": 0, "end": 0.1, "text": " Hallo "}]}
        self.assertEqual(normalize(data, 0.1), [{"id": "s00001", "start": 0.0, "end": 0.1,
            "text": "Hallo", "speaker": "UNBEKANNT"}])
        for bad in [{"start": -1, "end": 0, "text": "x"},
                    {"start": 0, "end": float("inf"), "text": "x"},
                    {"start": 0, "end": 10, "text": "x"}]:
            with self.assertRaises(JobError):
                normalize({"segments": [bad]}, 0.1)

    def test_orphan_files_and_output_cleanup_on_restart(self):
        partial = self.store.audio_dir / "temp.upload"
        partial.write_bytes(b"partial")
        orphan = self.store.audio_dir / ("a" * 32 + ".wav")
        orphan.write_bytes(self.raw)
        output = self.store.audio_dir / "asr-crash"
        output.mkdir()
        (output / "result.json").write_text("{}")
        Store(self.store.path)
        self.assertEqual(list(self.store.audio_dir.iterdir()), [])
