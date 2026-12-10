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


    def test_authenticated_http_pipeline_with_evidence_and_commit(self):
        import hashlib
        import tempfile
        import threading
        from pathlib import Path
        from server.app import Gateway
        from server.jobs import Store, JobError
        from whisperx_studio.remote_report import RemoteReport
        from whisperx_studio.test_reports import fixture, item

        class Provider:
            allowed = {"gemma4:e2b"}
            calls = []
            def models(self): return sorted(self.allowed)
            def request(self, route, payload=None, timeout=8):
                if route == "/api/show":
                    return {"model_info": {"model.context_length":8192}}
                if route == "/api/chat":
                    schema = payload["format"]
                    content = json.loads(payload["messages"][-1]["content"])
                    self.calls.append(schema)
                    if "approved" in schema["properties"]:
                        result = {"approved":[d["id"] for d in content["drafts"]],"rejected":[]}
                    else:
                        result = {"items":[item()]}
                    return {"done":True,"message":{"content":json.dumps(result)}}
                return {}

        p = payload("tasks")
        p["project"]["segments"] = [
            {k:s[k] for k in ("id","start","end","speaker","text")} for s in fixture()
        ]
        p["project"]["speakers"] = {"SPEAKER_00":"Vorsitz","SPEAKER_01":"Anna","SPEAKER_02":"Ben"}
        provider = Provider()
        token = "synthetic_test_token"
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory)/"jobs.db")
            with Gateway(("127.0.0.1",0),hashlib.sha256(token.encode()).hexdigest(),store,provider) as gateway:
                thread=threading.Thread(target=gateway.serve_forever,daemon=True)
                thread.start()
                try:
                    client=RemoteReport("http://127.0.0.1:"+str(gateway.server_port),token)
                    notices, reports = [], []
                    def commit(report):
                        self.assertEqual(store.status(notices[0])["state"],"succeeded")
                        reports.append(report)
                    client.generate(p["project"],p["model"],p["kind"],p["options"],threading.Event(),
                                    lambda _:None,notices.append,commit)
                    self.assertEqual(reports[0]["tasks"][0]["owner"],"Anna")
                    self.assertIn("s00004",reports[0]["tasks"][0]["sources"])
                    self.assertIn("(#s00004)",reports[0]["markdown"])
                    self.assertTrue(any("approved" in s["properties"] for s in provider.calls))
                    with self.assertRaises(JobError) as error:
                        store.status(notices[0])
                    self.assertEqual(error.exception.status,404)
                finally:
                    gateway.shutdown()
                    thread.join(3)
