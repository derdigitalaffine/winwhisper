"""Host-only administration console. No Docker socket in any web container."""
import argparse
from contextlib import closing
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from .auth import manage, SCOPES
from .llm import model_id

ROOT = Path(__file__).resolve().parent
STATES = ("queued", "running", "cancelling", "succeeded", "failed", "cancelled")
ASR = ("tiny", "base", "small", "medium", "large-v3")
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}")


def config(root):
    values = {}
    for line in (root / ".env").read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep:
            values[key] = value
    profile = values.get("WW_PROFILE")
    port = int(values.get("WW_PORT", "8765"))
    allowed = values.get("WW_LLM_MODELS", "").split(",")
    if profile not in ("cpu", "nvidia") or not 1024 <= port <= 65535 or not 1 <= len(allowed) <= 16 or not all(model_id(m) for m in allowed):
        raise ValueError("invalid stack config")
    return {"profile": profile, "port": port, "llm_models": allowed,
            "asr": values.get("WW_ASR_ENABLED") == "1", "tls": (root / ".state/tls.env").is_file()}


def queue_stats(root):
    path = root / ".state/jobs/jobs.sqlite3"
    if not path.is_file():
        return {"available": False, "counts": {}, "recent": []}
    # No SELECT of payload, result, idempotency key, digest or owner.
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        counts = {row["state"]: row["n"] for row in db.execute(
            "SELECT state,count(*) AS n FROM jobs GROUP BY state") if row["state"] in STATES}
        recent = [dict(row) for row in db.execute(
            "SELECT id,kind,state,model,created,updated FROM jobs ORDER BY created DESC LIMIT 50")]
    return {"available": True, "counts": counts, "recent": recent}


def run_fixed(root, args, timeout=8):
    result = subprocess.run(args, cwd=root, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            timeout=timeout, check=True, text=True, errors="replace")
    return result.stdout[:16000]


def diagnostics(root, cfg):
    result = {"gateway": False, "models": [], "gpu": [], "disk": None, "services": "Nicht verfügbar"}
    try:
        token = (root / ".state/discovery.token").read_text().strip()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        base = "http://127.0.0.1:" + str(cfg["port"])
        request = urllib.request.Request(base + "/v1/models", headers={"Authorization": "Bearer " + token})
        with opener.open(request, timeout=5) as response:
            data = json.loads(response.read(1024 * 1024))
        result["gateway"] = True
        result["models"] = [{"id": m["id"], "type": m["type"]} for m in data["models"]
                            if m.get("type") in ("asr", "llm") and model_id(m.get("id"))][:128]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        result["services"] = run_fixed(root, ["bash", "stack.sh", "status"])
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        import shutil
        usage = shutil.disk_usage(root / ".state")
        result["disk"] = {"total": usage.total, "free": usage.free}
    except OSError:
        pass
    try:
        raw = run_fixed(root, ["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                               "--format=csv,noheader,nounits"], timeout=4)
        for line in raw.splitlines()[:16]:
            cells = [x.strip() for x in line.split(",")]
            if len(cells) == 5:
                result["gpu"].append(dict(zip(("name","utilization","used_mib","total_mib","temperature"),cells)))
    except (OSError, subprocess.SubprocessError):
        pass
    return result


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Admin:
    def __init__(self, root, digest):
        self.root, self.digest = root, digest
        self.lock = threading.Lock()
        self.download = {"state": "idle"}

    def authorized(self, value):
        scheme, _, token = value.partition(" ")
        return scheme.lower() == "bearer" and bool(TOKEN_RE.fullmatch(token)) and hmac.compare_digest(
            hashlib.sha256(token.encode()).hexdigest(), self.digest)

    def start_download(self, kind, model):
        cfg = config(self.root)
        if kind == "llm" and model in cfg["llm_models"]:
            command = "pull"
        elif kind == "asr" and cfg["asr"] and model in ASR:
            command = "pull-asr"
        else:
            raise ValueError("model not allowed")
        with self.lock:
            if self.download["state"] == "running":
                raise RuntimeError("download running")
            self.download = {"state": "running", "type": kind, "model": model, "started": time.time()}
        def work():
            success = False
            try:
                # Explicit allowlist and fixed argv. No user-supplied path, shell or Docker args.
                subprocess.run(["bash", "stack.sh", command, model], cwd=self.root,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=7200, check=True)
                success = True
            except (OSError, subprocess.SubprocessError):
                pass
            finally:
                with self.lock:
                    self.download.update(state="succeeded" if success else "failed", finished=time.time())
        threading.Thread(target=work, daemon=True).start()

    def dashboard(self):
        cfg = config(self.root)
        return {"config": cfg, "queue": queue_stats(self.root), "system": diagnostics(self.root, cfg),
                "download": dict(self.download)}


class AdminServer(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, address, admin):
        self.admin = admin
        self.slots = threading.BoundedSemaphore(8)
        super().__init__(address, Handler)

    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(10)
        return sock, addr

    def process_request(self, request, address):
        if not self.slots.acquire(False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()

    def handle_error(self, *args):
        pass


class Handler(BaseHTTPRequestHandler):
    server_version = "WinWhisperAdmin"
    sys_version = ""
    def log_message(self, *args):
        pass

    def respond(self, status, body, mime="application/json"):
        raw = json.dumps(body, ensure_ascii=False).encode() if mime == "application/json" else body
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)
        self.close_connection = True

    def dispatch(self):
        # DNS rebinding protection. No CORS, cookies, or credentials in URLs.
        host = "127.0.0.1:" + str(self.server.server_port)
        if self.headers.get_all("Host", []) != [host]:
            return self.respond(403, {"code":"host_denied"})
        origins = self.headers.get_all("Origin", [])
        if origins and origins != ["http://" + host]:
            return self.respond(403, {"code":"origin_denied"})
        path = urlsplit(self.path)
        if path.query or path.fragment or path.netloc:
            return self.respond(400, {"code":"invalid_route"})
        if self.command in ("GET","HEAD") and path.path in ("/","/admin.js","/admin.css"):
            name, mime = {"/":("admin.html","text/html; charset=utf-8"),
                           "/admin.js":("admin.js","text/javascript; charset=utf-8"),
                           "/admin.css":("admin.css","text/css; charset=utf-8")}[path.path]
            return self.respond(200,(ROOT/name).read_bytes(),mime)
        auth = self.headers.get_all("Authorization", [])
        if len(auth) != 1 or not self.server.admin.authorized(auth[0]):
            return self.respond(401,{"code":"unauthorized"})
        admin = self.server.admin
        registry = admin.root / ".state/auth/keys.json"
        try:
            if self.command == "GET" and path.path == "/api/dashboard":
                return self.respond(200,admin.dashboard())
            if self.command == "GET" and path.path == "/api/tokens":
                return self.respond(200,manage(registry,"list"))
            if self.command == "POST" and path.path in ("/api/tokens","/api/download"):
                if origins != ["http://" + host]:
                    return self.respond(403,{"code":"origin_required"})
                length = self.headers.get_all("Content-Length", [])
                if self.headers.get("Transfer-Encoding") or len(length)!=1 or not re.fullmatch(r"[0-9]{1,5}",length[0]) or int(length[0])>8192 or self.headers.get_content_type()!="application/json":
                    return self.respond(400,{"code":"invalid_body"})
                data=json.loads(self.rfile.read(int(length[0])))
                if not isinstance(data,dict):
                    raise ValueError()
                if path.path == "/api/download":
                    if set(data)!={"type","model"} or not all(isinstance(v,str) for v in data.values()):
                        raise ValueError()
                    admin.start_download(data["type"],data["model"])
                    return self.respond(202,{"accepted":True})
                action=data.get("action")
                if action=="issue" and set(data)=={"action","label","scopes","days"}:
                    if not isinstance(data["label"],str) or not isinstance(data["scopes"],list) or not all(isinstance(s,str) for s in data["scopes"]) or type(data["days"]) is not int:
                        raise ValueError()
                    result=manage(registry,action,data["label"],data["scopes"],data["days"])
                elif action=="rotate" and set(data)=={"action","id","days"} and type(data["days"]) is int and isinstance(data["id"],str):
                    result=manage(registry,action,days=data["days"],key_id=data["id"])
                elif action=="revoke" and set(data)=={"action","id"} and isinstance(data["id"],str):
                    result=manage(registry,action,key_id=data["id"])
                else:
                    raise ValueError()
                return self.respond(200,result)
            return self.respond(404,{"code":"not_found"})
        except (ValueError,TypeError,KeyError,RecursionError):
            return self.respond(400,{"code":"invalid_request"})
        except RuntimeError:
            return self.respond(409,{"code":"operation_busy"})
        except (OSError,sqlite3.Error):
            return self.respond(503,{"code":"unavailable"})

    do_GET = do_HEAD = do_POST = dispatch


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description="WinWhisper local administration")
    parser.add_argument("--port",type=int,default=8790)
    args=parser.parse_args()
    if not 1024<=args.port<=65535 or os.geteuid()==0:
        parser.error("normaler Installationsbenutzer und Port 1024–65535 erforderlich")
    config(ROOT)
    import fcntl
    state=ROOT/".state"
    if state.is_symlink():
        parser.error("state darf kein Symlink sein")
    path=state/"admin.token"
    lockpath=state/"admin.lock"
    if path.is_symlink() or lockpath.is_symlink():
        parser.error("Admin-Dateien dürfen keine Symlinks sein")
    with lockpath.open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if not path.exists():
            with path.open("x") as f:
                f.write(secrets.token_urlsafe(32)+"\n")
        os.chmod(path,0o600)
        token=path.read_text().strip()
        if not TOKEN_RE.fullmatch(token):
            parser.error("Admin-Token ungültig")
        with AdminServer(("127.0.0.1",args.port),Admin(ROOT,hashlib.sha256(token.encode()).hexdigest())) as server:
            print("Adminportal: http://127.0.0.1:"+str(args.port),flush=True)
            print("Separates Admin-Token: server/.state/admin.token (nur lokal; nicht in Logs)",flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass

if __name__=="__main__":
    main()
