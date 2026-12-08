"""Local-only project operations and explicit remote mode guard."""
import os
import time
import wave
import shutil
import threading
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "container"))

class ThinTest(unittest.TestCase):
    def test_project_core_without_ml(self):
        with tempfile.TemporaryDirectory() as root:
            os.environ["WINWHISPER_DATA"] = root
            from whisperx_studio.thin_service import ThinService
            service = ThinService(emit=lambda *args: None)
            self.assertFalse(service.settings["live"])
            self.assertFalse(service.settings["diarize"])
            self.assertEqual(service.models, [])
            self.assertEqual(service.state()["project"], False)
            for name in ("transcribe", "generate", "warmup_asr", "setup_speakers"):
                with self.assertRaises(ValueError):
                    service.command(name, {})
            for key in ("live", "diarize"):
                with self.assertRaises(ValueError):
                    service.command("settings", {key: True})
            # Supply only the pinned FFmpeg wheel binary, independent of host tools.
            import imageio_ffmpeg
            bindir = Path(root) / "bin"
            bindir.mkdir()
            binary = bindir / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
            shutil.copy2(imageio_ffmpeg.get_ffmpeg_exe(), binary)
            old_path = os.environ.get("PATH", "")
            self.addCleanup(os.environ.__setitem__, "PATH", old_path)
            os.environ["PATH"] = str(bindir) + os.pathsep + old_path
            source = Path(root) / "synthetic.wav"
            with wave.open(str(source), "wb") as w:
                w.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                w.writeframes(b"\0\0" * 16000)
            service.command("load_audio", {"path": str(source)})
            deadline = time.monotonic() + 15
            while service.busy and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertFalse(service.busy)
            self.assertTrue(service.state()["project"], service.status)
            self.assertAlmostEqual(service.doc.duration, 1.0, places=2)
            service.command("trim", {"start": 0.25, "end": 0.75})
            self.assertAlmostEqual(service.doc.duration, 0.5, places=2)
            # Exercise the actual project commit path using a synthetic provider.
            from unittest.mock import patch
            def fake_transcribe(client, path, model, language, cancel, progress, notice, commit):
                with wave.open(str(path), "rb") as w:
                    self.assertEqual(w.getnframes(), 8000)
                commit({"type": "asr", "model": model,
                        "segments": [{"start": 0.0, "end": 0.4, "text": "Test", "speaker": "UNBEKANNT"}]})
            with patch("whisperx_studio.remote_asr.RemoteASR.transcribe", fake_transcribe):
                service.remote_transcribe_work({"url": "http://127.0.0.1:8765", "token": "synthetic"}, threading.Event())
            self.assertEqual(service.project["segments"][0]["text"], "Test")
            self.assertFalse(list(Path(service.project["directory"]).glob("remote-*.wav")))
            self.assertNotIn("torch", sys.modules)
            self.assertNotIn("whisperx", sys.modules)
            self.assertNotIn("huggingface_hub", sys.modules)
            service.command("shutdown", {})

if __name__ == "__main__":
    unittest.main()
