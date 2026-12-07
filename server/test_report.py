import json
import unittest
from server.report import validate_report, generate_report_job, KINDS
from server.jobs import JobError

def payload(kind="minutes"):
    return {"type":"report", "model":"gemma4:e2b", "kind":kind,
            "options":{"language":"de","detail":"detailed","focus":"","verify":True,"include_sources":True},
            "project":{"title":"Test","date":"2026-01-01","context":"","preliminary":False,
                       "speakers":{},"segments":[{"id":"s00001","start":0,"end":1,"speaker":"A","text":"Test."}]}}

class ReportTest(unittest.TestCase):
    def test_validation(self):
        for kind in KINDS:
            self.assertEqual(validate_report(payload(kind))["kind"], kind)
        for key in ("directory", "source", "url"):
            p=payload()
            p["project"][key]="/tmp/private"
            with self.assertRaises(JobError):
                validate_report(p)
        p=payload()
        p["project"]["segments"] *= 2
        with self.assertRaises(JobError):
            validate_report(p)

    def test_existing_pipeline_boundary(self):
        from pathlib import Path
        class Provider:
            def models(self): return ["gemma4:e2b"]
            def request(self, route, payload=None, timeout=8):
                if route == "/api/show": return {"model_info": {"model.context_length":8192}}
                if route == "/api/chat":
                    return {"done":True,"message":{"content":json.dumps({"items":[]})}}
                return {}
        for kind in KINDS:
            result=generate_report_job(Provider(),validate_report(payload(kind)),lambda:False)
            self.assertEqual(result["report"]["kind"],kind)
            self.assertEqual(result["report"]["sources"][0]["id"],"s00001")
            self.assertIn("prompt_hash",result["report"])
            self.assertIn("markdown",result["report"])
