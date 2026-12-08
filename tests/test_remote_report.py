import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"container"))
from whisperx_studio.remote_report import report_project, validated_result, OPTIONS

class ReportClientTest(unittest.TestCase):
    def test_minimal_snapshot_and_validation(self):
        raw={"directory":"/secret", "source":"/secret.wav","segments":[{"id":"s00001","start":0,"end":1,"speaker":"A","text":"Test","words":[1]}]}
        project=report_project(raw)
        self.assertNotIn("directory",project)
        self.assertNotIn("source",project)
        self.assertNotIn("words",project["segments"][0])
        r={"type":"report","model":"gemma4:e2b","report":{"kind":"minutes","model":"gemma4:e2b","options":OPTIONS,"sources":project["segments"],"speakers":{},"markdown":"# Test","items":[{"text":"Test","sources":["s00001"]}],"prompt_version":"v1","prompt_hash":"a"*64}}
        self.assertEqual(validated_result(r,project,"gemma4:e2b","minutes",OPTIONS)["kind"],"minutes")
        r["report"]["items"][0]["sources"]=["s99999"]
        with self.assertRaises(ValueError):
            validated_result(r,project,"gemma4:e2b","minutes",OPTIONS)
if __name__=="__main__":
    unittest.main()
