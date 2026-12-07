"""Local-only project operations and explicit remote mode guard."""
import importlib.util
import os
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
            self.assertNotIn("torch", sys.modules)
            self.assertNotIn("whisperx", sys.modules)
            self.assertNotIn("huggingface_hub", sys.modules)
            service.command("shutdown", {})

if __name__ == "__main__":
    unittest.main()
