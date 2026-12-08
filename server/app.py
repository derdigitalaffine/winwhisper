"""Loopback development gateway with a bounded persistent LLM queue."""
import fcntl
import hashlib
import io
import hmac
import json
import os
import re
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from .jobs import JobError, Store
from .llm import Ollama, OpenWebUI, Worker, validate
from .asr import WhisperX, receive_audio, decode_opus, MODELS, LANGUAGES
from .auth import Auth
from .report import validate_report, report_model, MAX_BODY as MAX_REPORT_BODY
from .live_asr import LiveSessions, SESSION_ID as LIVE_SESSION_ID

MAX_BODY = 192 * 1024
JOB_ROUTE = re.compile(r"/v1/jobs/([a-f0-9]{32})(?:/(result|cancel))?")
IDEMPOTENCY = re.compile(r"[A-Za-z0-9_-]{16,128}")


def load_hash(path):
    value = Path(path).read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[a-f0-9]{64}", value):
        raise ValueError("Invalid discovery hash")
    return value


class Gateway(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, token_hash, store=None, provider=None, asr=None, registry=None):
        self.auth = Auth(token_hash, registry)
        self.store = store
        self.provider = provider
        self.asr = asr
        self.live = LiveSessions(store, asr) if store is not None and asr is not None else None
        self.worker = Worker(store, provider, asr) if store is not None and provider is not None else None
        self.slots = threading.BoundedSemaphore(16)
        super().__init__(address, Handler)
        if self.worker:
            self.worker.thread.start()

    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(10)
        return sock, address

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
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

    def handle_error(self, request, address):
        pass  # Avoid payload fragments in request exception logs.

    def server_close(self):
        if self.live:
            self.live.close()
        if self.worker:
            self.worker.stop.set()
            self.worker.thread.join(timeout=2)
        super().server_close()

    def asr_models(self):
        if not self.asr or not self.worker or not self.worker.thread.is_alive():
            return []
        try:
            return self.asr.models()
        except Exception:
            return []

    def models(self):
        if not self.worker or not self.worker.thread.is_alive():
            return []
        try:
            return self.provider.models()
        except Exception:
            return []


class Handler(BaseHTTPRequestHandler):
    server_version = "WinWhisperGateway"
    sys_version = ""

    def log_message(self, *_):
        pass

    def reply(self, status, value):
        data = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        if status == 401:
            self.send_header("WWW-Authenticate", "Bearer")
        if status == 429:
            self.send_header("Retry-After", "5")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)
        self.close_connection = True

    def principal(self):
        values = self.headers.get_all("Authorization", [])
        if len(values) != 1:
            return None
        scheme, _, token = values[0].partition(" ")
        if scheme.lower() != "bearer":
            return None
        try:
            principal = self.server.auth.authenticate(token)
        except (OSError, ValueError, KeyError, TypeError):
            raise JobError(503, "auth_unavailable") from None
        return principal

    @staticmethod
    def require(principal, scope):
        if scope not in principal.scopes:
            raise JobError(403, "scope_required")

    def body(self, limit=MAX_BODY):
        lengths = self.headers.get_all("Content-Length", [])
        if (self.headers.get("Transfer-Encoding") or len(lengths) != 1 or
                not re.fullmatch(r"[0-9]{1,10}", lengths[0])):
            raise JobError(400, "invalid_content_length")
        length = int(lengths[0])
        if length > limit:
            raise JobError(413, "payload_too_large")
        if self.headers.get_content_type() != "application/json":
            raise JobError(415, "json_required")
        try:
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError()
            return json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeError, RecursionError):
            raise JobError(400, "invalid_json") from None

    def dispatch(self):
        try:
            path = urlsplit(self.path).path
            if self.command in ("GET", "HEAD") and path == "/health/live":
                return self.reply(200, {"status": "alive"})
            if self.command in ("GET", "HEAD") and path == "/health/ready":
                ready = bool(self.server.models() or self.server.asr_models())
                return self.reply(200 if ready else 503, {"status": "ready" if ready else "not_ready"})
            principal = self.principal()
            if principal is None:
                return self.reply(401, {"code": "unauthorized"})
            if path == "/v1/me" and self.command in ("GET", "HEAD"):
                return self.reply(200, {"owner": principal.owner, "scopes": sorted(principal.scopes)})
            if self.command in ("GET", "HEAD"):
                if path in ("/v1/capabilities", "/v1/models"):
                    self.require(principal, "models:read")
                    models = self.server.models()
                    asr = self.server.asr_models()
                    ready = bool(models or asr)
                    if path == "/v1/models":
                        return self.reply(200, {"models": [{"id": m, "type": "llm"} for m in models] +
                                                [{"id": m, "type": "asr"} for m in asr],
                                                "inference_ready": ready})
                    return self.reply(200, {"api_version": "1.0", "stage": "asr_preview" if self.server.asr else "llm_preview" if self.server.worker else "foundation",
                        "inference_ready": ready, "job_types": (["llm"] if models else []) + (["report"] if any(report_model(m) for m in models) else []) + (["asr"] if asr else []) + (["live"] if self.server.live and self.server.live.available() else []),
                        "configured_profile": os.environ.get("WW_PROFILE", "cpu"),
                        "features": {"asr": bool(asr), "llm": bool(models), "reports": any(report_model(m) for m in models),
                                     "diarization": bool(self.server.asr and self.server.asr.diarization_available()),
                                     "live": bool(self.server.live and self.server.live.available())}})
            if self.command == "POST" and path == "/v1/live":
                self.require(principal, "jobs:submit")
                if not self.server.live or not self.server.live.available():
                    raise JobError(501, "live_asr_unavailable")
                data = self.body()
                if not isinstance(data, dict):
                    raise JobError(400, "invalid_live_options")
                return self.reply(201, self.server.live.start(principal.owner, data.get("model"), data.get("language", "auto")))
            live_match = re.fullmatch(r"/v1/live/([a-f0-9]{32})(?:/(audio|stop))?", path)
            if live_match and self.server.live:
                ident, action = live_match.groups()
                if self.command == "GET" and action is None:
                    self.require(principal, "jobs:read")
                    query = urlsplit(self.path).query
                    params = dict(item.split("=", 1) if "=" in item else (item, "") for item in query.split("&") if item)
                    if set(params) - {"after"}:
                        raise JobError(400, "invalid_live_cursor")
                    after = params.get("after", "0")
                    if not re.fullmatch(r"[0-9]{1,10}", after):
                        raise JobError(400, "invalid_live_cursor")
                    return self.reply(200, self.server.live.poll(ident, principal.owner, int(after)))
                if self.command == "POST" and action == "audio":
                    self.require(principal, "jobs:submit")
                    lengths = self.headers.get_all("Content-Length", [])
                    sequence = self.headers.get_all("X-WW-Sequence", [])
                    if self.headers.get("Transfer-Encoding") or len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,8}", lengths[0]) or len(sequence) != 1 or not re.fullmatch(r"[0-9]{1,10}", sequence[0]):
                        raise JobError(400, "invalid_live_audio")
                    if self.headers.get_content_type() != "audio/ogg" or self.headers.get_param("codecs") != "opus":
                        raise JobError(415, "live_opus_required")
                    length = int(lengths[0])
                    if not 0 < length <= 256 * 1024:
                        raise JobError(413 if length > 256 * 1024 else 400, "invalid_live_audio")
                    raw = self.rfile.read(length)
                    if len(raw) != length:
                        raise JobError(400, "incomplete_live_audio")
                    current = self.principal()
                    if current is None or current.owner != principal.owner:
                        raise JobError(401, "unauthorized")
                    self.require(current, "jobs:submit")
                    digest = hashlib.sha256(raw).hexdigest()
                    upload = receive_audio(io.BytesIO(raw), length, digest, self.server.store, media_type="audio/ogg")
                    decoded = None
                    try:
                        decoded = decode_opus(upload, self.server.store)
                        pcm = decoded.read_bytes()[44:]
                        return self.reply(200, self.server.live.append(ident, principal.owner, int(sequence[0]), pcm))
                    finally:
                        upload.unlink(missing_ok=True)
                        if decoded is not None:
                            import shutil
                            shutil.rmtree(decoded.parent, ignore_errors=True)
                if self.command == "POST" and action == "stop":
                    self.require(principal, "jobs:submit")
                    return self.reply(200, self.server.live.stop(ident, principal.owner))
                if self.command == "DELETE" and action is None:
                    self.require(principal, "jobs:delete")
                    return self.reply(200, self.server.live.delete(ident, principal.owner))
            if self.command == "POST" and path in ("/v1/jobs", "/v1/jobs/report"):
                self.require(principal, "jobs:submit")
                if self.server.store is None:
                    raise JobError(501, "inference_not_implemented")
                if not self.server.worker or not self.server.worker.thread.is_alive():
                    raise JobError(503, "worker_unavailable")
                keys = self.headers.get_all("Idempotency-Key", [])
                if len(keys) != 1 or not IDEMPOTENCY.fullmatch(keys[0]):
                    raise JobError(400, "idempotency_key_required")
                payload = validate_report(self.body(MAX_REPORT_BODY)) if path.endswith('/report') else validate(self.body())
                # Model must be configured; the worker checks actual installation.
                if payload["model"] not in self.server.provider.allowed:
                    raise JobError(400, "model_not_allowed")
                job, created = self.server.store.submit(payload, keys[0], owner=principal.owner)
                return self.reply(202 if created else 200, job)
            if self.command == "POST" and path == "/v1/jobs/asr":
                self.require(principal, "jobs:submit")
                if self.server.store is None or not self.server.asr:
                    raise JobError(501, "asr_not_enabled")
                if not self.server.worker.thread.is_alive():
                    raise JobError(503, "worker_unavailable")
                keys = self.headers.get_all("Idempotency-Key", [])
                if len(keys) != 1 or not IDEMPOTENCY.fullmatch(keys[0]):
                    raise JobError(400, "idempotency_key_required")
                def header(name):
                    values = self.headers.get_all(name, [])
                    if len(values) != 1:
                        raise JobError(400, "invalid_audio_metadata")
                    return values[0]
                def optional_header(name, default):
                    values = self.headers.get_all(name, [])
                    if not values:
                        return default
                    if len(values) != 1:
                        raise JobError(400, "invalid_audio_metadata")
                    return values[0]
                model, language = header("X-WW-Model"), header("X-WW-Language")
                diarization_header = optional_header("X-WW-Diarize", "false")
                speaker_count_header = optional_header("X-WW-Speaker-Count", "auto")
                digest = header("X-WW-SHA256")
                length = header("Content-Length")
                if self.headers.get("Transfer-Encoding") or not re.fullmatch(r"[0-9]{1,10}", length):
                    raise JobError(400, "invalid_content_length")
                media_type = self.headers.get_content_type()
                if media_type not in ("audio/wav", "audio/ogg"):
                    raise JobError(415, "unsupported_audio_type")
                if media_type == "audio/ogg" and self.headers.get_param("codecs") != "opus":
                    raise JobError(415, "opus_required")
                if model not in MODELS or language not in LANGUAGES:
                    raise JobError(400, "invalid_asr_options")
                if diarization_header not in ("true", "false") or speaker_count_header not in ("auto", *[str(n) for n in range(1, 16)]):
                    raise JobError(400, "invalid_asr_options")
                diarize = diarization_header == "true"
                speaker_count = "auto" if speaker_count_header == "auto" else int(speaker_count_header)
                if diarize and not self.server.asr.diarization_available():
                    raise JobError(501, "diarization_unavailable")
                if model not in self.server.asr_models():
                    raise JobError(409, "asr_model_unavailable")
                temp = receive_audio(self.rfile, int(length), digest, self.server.store,
                                     media_type=media_type)
                decoded = None
                try:
                    # A token may have been revoked during a long upload.
                    current = self.principal()
                    if current is None or current.owner != principal.owner:
                        raise JobError(401, "unauthorized")
                    self.require(current, "jobs:submit")
                    decoded = decode_opus(temp, self.server.store) if media_type == "audio/ogg" else temp
                    job, created = self.server.store.submit(
                        {"type": "asr", "model": model, "language": language, "diarize": diarize,
                         "speaker_count": speaker_count, "sha256": digest},
                        keys[0], audio=decoded, owner=principal.owner)
                    return self.reply(202 if created else 200, job)
                finally:
                    temp.unlink(missing_ok=True)
                    if decoded is not None and decoded is not temp:
                        import shutil
                        shutil.rmtree(decoded.parent, ignore_errors=True)
            match = JOB_ROUTE.fullmatch(path)
            if match and self.server.store is not None:
                job, sub = match.groups()
                if self.command in ("GET", "HEAD"):
                    self.require(principal, "jobs:read")
                    if sub == "result":
                        return self.reply(200, self.server.store.result(job, owner=principal.owner))
                    if sub is None:
                        return self.reply(200, self.server.store.status(job, owner=principal.owner))
                if self.command == "POST" and sub == "cancel":
                    self.require(principal, "jobs:cancel")
                    return self.reply(200, self.server.store.cancel(job, owner=principal.owner))
                if self.command == "DELETE" and sub is None:
                    self.require(principal, "jobs:delete")
                    self.server.store.delete(job, owner=principal.owner)
                    return self.reply(200, {"deleted": True})
            return self.reply(404, {"code": "not_found"})
        except JobError as exc:
            return self.reply(exc.status, {"code": exc.code})
        except sqlite3.Error:
            return self.reply(503, {"code": "job_store_unavailable"})
        except TimeoutError:
            return self.reply(408, {"code": "upload_timeout"})
        except ValueError:
            return self.reply(400, {"code": "invalid_request"})
        except OSError:
            return self.reply(503, {"code": "storage_unavailable"})

    do_GET = do_HEAD = do_POST = do_DELETE = do_PUT = do_PATCH = dispatch


if __name__ == "__main__":
    os.umask(0o077)
    data = Path("/var/lib/winwhisper")
    # SQLite startup recovery assumes a single gateway process per storage directory.
    with (data / "instance.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        allowed = [m.strip() for m in os.environ.get("WW_LLM_MODELS", "gemma4:e2b,qwen3:14b-q4_K_M").split(",") if m.strip()]
        openwebui_key = os.environ.get("WW_OPENWEBUI_API_KEY_FILE", "")
        llm = OpenWebUI(allowed, openwebui_key) if openwebui_key else Ollama(allowed)
        asr = WhisperX(os.environ.get("WW_PROFILE", "cpu"), llm) if os.environ.get("WW_ASR_ENABLED") == "1" else None
        with Gateway(("0.0.0.0", 8765), load_hash("/run/secrets/discovery_hash"),
                     Store(data / "jobs.sqlite3"), llm, asr, registry="/run/auth/keys.json") as server:
            print("WinWhisper LLM preview gateway started.", flush=True)
            server.serve_forever()
