import hashlib
import json
import tempfile
import threading
import unittest
import http.client
from pathlib import Path
from unittest.mock import patch
from server.admin import Admin, AdminServer, queue_stats
from server.jobs import Store

class AdminTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        (self.root/".state/auth").mkdir(parents=True)
        (self.root/".state/jobs").mkdir()
        (self.root/".state/auth/keys.json").write_text('{"version":1,"keys":[]}')
        (self.root/".env").write_text("WW_PROFILE=cpu\nWW_PORT=8765\nWW_LLM_MODELS=gemma4:e2b\nWW_ASR_ENABLED=0\n")
        self.store=Store(self.root/".state/jobs/jobs.sqlite3")
        self.store.submit({"type":"llm","model":"gemma4:e2b","text":"PRIVATE_TEST_CONTENT"},"secret-idem")
        self.token="a"*43
        self.admin=Admin(self.root,hashlib.sha256(self.token.encode()).hexdigest())
        self.server=AdminServer(("127.0.0.1",0),self.admin)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.host="127.0.0.1:"+str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(3)

    def request(self,path,body=None,token=None,host=None,origin=None):
        headers={"Host":host or self.host}
        if token is not None: headers["Authorization"]="Bearer "+token
        if origin is not None: headers["Origin"]=origin
        if body is not None: headers["Content-Type"]="application/json"
        conn=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=5)
        try:
            conn.request("GET" if body is None else "POST",path,body=json.dumps(body) if body is not None else None,headers=headers)
            r=conn.getresponse()
            raw=r.read()
            return r.status,raw,r.getheaders()
        finally: conn.close()

    def test_auth_and_origin(self):
        self.assertEqual(self.request("/api/tokens")[0],401)
        self.assertEqual(self.request("/api/tokens",token="b"*43)[0],401)
        self.assertEqual(self.request("/",host="evil.example")[0],403)
        self.assertEqual(self.request("/api/tokens",token=self.token,origin="http://evil.example")[0],403)
        data={"action":"issue","label":"office","scopes":["models:read"],"days":30}
        self.assertEqual(self.request("/api/tokens",data,self.token)[0],403)
        code,raw,_=self.request("/api/tokens",data,self.token,origin="http://"+self.host)
        self.assertEqual(code,200)
        created=json.loads(raw)
        self.assertNotIn(created["token"],(self.root/".state/auth/keys.json").read_text())
        self.assertNotIn(b"sha256",self.request("/api/tokens",token=self.token)[1])
        self.assertEqual(self.request("/api/tokens",token=created["token"])[0],401)

    def test_content_free_queue_and_static(self):
        stats=queue_stats(self.root)
        self.assertEqual(stats["counts"]["queued"],1)
        self.assertNotIn("PRIVATE_TEST_CONTENT",json.dumps(stats))
        self.assertNotIn("secret-idem",json.dumps(stats))
        code,_,headers=self.request("/")
        self.assertEqual(code,200)
        self.assertIn("Content-Security-Policy",dict(headers))
        self.assertEqual(self.request("/api/jobs/result",token=self.token)[0],404)

    def test_download_allowlist(self):
        for kind,model in [("llm","unapproved"),("asr","small"),("llm","--help")]:
            with self.assertRaises(ValueError): self.admin.start_download(kind,model)
        with patch("server.admin.subprocess.run") as run:
            self.admin.start_download("llm","gemma4:e2b")
            import time
            deadline=time.monotonic()+2
            while self.admin.download["state"]=="running" and time.monotonic()<deadline: time.sleep(.01)
            self.assertEqual(self.admin.download["state"],"succeeded")
            self.assertEqual(run.call_args.args[0],["bash","stack.sh","pull","gemma4:e2b"])


    def test_dashboard_and_credential_lifecycle(self):
        origin="http://"+self.host
        with patch("server.admin.diagnostics", return_value={"gateway":True,"models":[],"gpu":[],"disk":None,"services":"test"}):
            code,raw,_=self.request("/api/dashboard",token=self.token)
        self.assertEqual(code,200)
        self.assertEqual(json.loads(raw)["queue"]["counts"]["queued"],1)
        self.assertNotIn(b"PRIVATE_TEST_CONTENT",raw)
        data={"action":"issue","label":"office","scopes":["models:read"],"days":30}
        code,raw,_=self.request("/api/tokens",data,self.token,origin=origin)
        self.assertEqual(code,200)
        first=json.loads(raw)
        code,raw,_=self.request("/api/tokens",{"action":"rotate","id":first["id"],"days":60},self.token,origin=origin)
        self.assertEqual(code,200)
        second=json.loads(raw)
        self.assertEqual(first["owner"],second["owner"])
        self.assertNotEqual(first["token"],second["token"])
        self.assertEqual(self.request("/api/tokens",{"action":"revoke","id":second["id"]},self.token,origin=origin)[0],200)
        rows=json.loads(self.request("/api/tokens",token=self.token)[1])
        self.assertTrue(all(k["revoked"] for k in rows))
        self.assertEqual(self.request("/api/download",{"type":"llm","model":"unapproved"},self.token,origin=origin)[0],400)
