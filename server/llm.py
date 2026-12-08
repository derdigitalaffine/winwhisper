"""Internal text-model providers; no user-supplied URLs, tools or cloud fallback."""
import json
import re
import threading
import time
import urllib.error
import urllib.request
from .jobs import JobError

MODEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}")
MAX_TEXT = 24000
MAX_OUTPUT_BYTES = 1024 * 1024


def model_id(value):
    return isinstance(value, str) and bool(MODEL_RE.fullmatch(value)) and not value.lower().endswith(("-cloud", ":cloud"))


def validate(payload):
    if not isinstance(payload, dict) or set(payload) != {"type", "model", "text"}:
        raise JobError(400, "invalid_payload")
    if payload["type"] != "llm" or not model_id(payload["model"]):
        raise JobError(400, "invalid_type_or_model")
    if not isinstance(payload["text"], str) or not payload["text"].strip() or len(payload["text"]) > MAX_TEXT:
        raise JobError(400, "invalid_text")
    try:
        payload["text"].encode("utf-8")
    except UnicodeError:
        raise JobError(400, "invalid_text") from None
    return payload


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Ollama:
    def __init__(self, allowed):
        self.allowed = frozenset(allowed)
        if not all(model_id(model) for model in self.allowed):
            raise ValueError("Invalid configured model allowlist")
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(self, route, payload=None, timeout=5):
        body = None if payload is None else json.dumps(payload).encode()
        req = urllib.request.Request("http://ollama:11434" + route, data=body,
                                     headers={"Content-Type": "application/json"})
        with self.opener.open(req, timeout=timeout) as response:
            raw = response.read(MAX_OUTPUT_BYTES + 1)
        if len(raw) > MAX_OUTPUT_BYTES:
            raise ValueError("response_too_large")
        return json.loads(raw)

    def models(self):
        data = self.request("/api/tags")
        return sorted({m["name"] for m in data["models"] if isinstance(m, dict)
            and m.get("name") in self.allowed and not m.get("remote_host") and not m.get("remote_model")})

    def generate(self, payload):
        if payload["model"] not in self.models():
            raise JobError(409, "model_unavailable")
        result = self.request("/api/chat", {
            "model": payload["model"], "stream": False, "keep_alive": 0,
            "messages": [{"role": "user", "content": payload["text"]}],
            "options": {"num_predict": 2048, "num_ctx": 8192},
        }, timeout=180)
        text = result.get("message", {}).get("content")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("invalid_response")
        return {"type": "llm", "model": payload["model"], "text": text,
                "done_reason": result.get("done_reason")}


class OpenWebUI:
    """OpenWebUI-backed text provider with a fixed HTTPS origin and model allowlist.

    The small Ollama-shaped compatibility surface is consumed by the existing
    structured-report pipeline. Credentials are read from a mounted secret file
    and never included in errors or logs.
    """
    BASE = "https://llm.bachberg.de"

    def __init__(self, allowed, key_file):
        self.allowed = frozenset(allowed)
        if not self.allowed or not all(model_id(model) for model in self.allowed):
            raise ValueError("Invalid OpenWebUI model allowlist")
        with open(key_file, "r", encoding="ascii") as secret:
            key = secret.read(4096).strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]{20,256}", key):
            raise ValueError("Invalid OpenWebUI API key")
        self.key = key
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        self._models = None
        self._models_at = 0.0
        self._lock = threading.Lock()

    def _request(self, route, payload=None, timeout=30):
        if route not in ("/api/v1/models", "/api/chat/completions"):
            raise ValueError("invalid_provider_route")
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(self.BASE + route, data=body, headers={
            "Authorization": "Bearer " + self.key,
            "Accept": "application/json",
            "Content-Type": "application/json",
        })
        try:
            with self.opener.open(req, timeout=timeout) as response:
                raw = response.read(MAX_OUTPUT_BYTES + 1)
        except (OSError, urllib.error.URLError, urllib.error.HTTPError):
            raise RuntimeError("openwebui_request_failed") from None
        if len(raw) > MAX_OUTPUT_BYTES:
            raise RuntimeError("response_too_large")
        try:
            return json.loads(raw)
        except (ValueError, UnicodeError):
            raise RuntimeError("invalid_response") from None

    def models(self):
        with self._lock:
            now = time.monotonic()
            if self._models is not None and now - self._models_at < 30:
                return list(self._models)
            data = self._request("/api/v1/models")
            entries = data.get("data", data) if isinstance(data, dict) else data
            if not isinstance(entries, list):
                raise ValueError("invalid_model_list")
            available = {m.get("id") for m in entries if isinstance(m, dict)}
            self._models = sorted(self.allowed & available)
            self._models_at = now
            return list(self._models)

    def _chat(self, payload, timeout):
        model = payload.get("model")
        if model not in self.allowed or model not in self.models():
            raise JobError(409, "model_unavailable")
        options = payload.get("options", {})
        request = {
            "model": model,
            "messages": payload.get("messages", []),
            "stream": False,
            "max_tokens": min(8192, max(1, int(options.get("num_predict", 2048)))),
        }
        for name in ("temperature", "top_p", "top_k", "seed"):
            if name in options:
                request[name] = options[name]
        if payload.get("format"):
            request["response_format"] = {"type": "json_object"}
        raw = self._request("/api/chat/completions", request, timeout=timeout)
        choices = raw.get("choices") if isinstance(raw, dict) else None
        choice = choices[0] if isinstance(choices, list) and choices else {}
        message = choice.get("message", {}) if isinstance(choice, dict) else {}
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise ValueError("invalid_response")
        return {"message": {"content": content}, "done": True,
                "done_reason": choice.get("finish_reason") or "stop"}

    def request(self, route, payload=None, timeout=5):
        if route == "/api/tags" and payload is None:
            return {"models": [{"name": name} for name in self.models()]}
        if route == "/api/show" and isinstance(payload, dict) and payload.get("model") in self.allowed:
            if payload["model"] not in self.models():
                raise JobError(409, "model_unavailable")
            return {"model_info": {"context_length": 8192}}
        if route == "/api/ps" and payload is None:
            return {"models": []}
        if route == "/api/generate" and isinstance(payload, dict) and payload.get("model") in self.allowed:
            return {"done": True}
        if route == "/api/chat" and isinstance(payload, dict):
            return self._chat(payload, timeout)
        raise ValueError("invalid_provider_route")

    def generate(self, payload):
        if payload["model"] not in self.models():
            raise JobError(409, "model_unavailable")
        result = self.request("/api/chat", {
            "model": payload["model"], "messages": [{"role": "user", "content": payload["text"]}],
            "options": {"num_predict": 2048},
        }, timeout=180)
        text = result.get("message", {}).get("content")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("invalid_response")
        return {"type": "llm", "model": payload["model"], "text": text,
                "done_reason": result.get("done_reason")}


class Worker:
    def __init__(self, store, provider, asr=None):
        self.store = store
        self.provider = provider
        self.asr = asr
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, name="llm-worker", daemon=True)

    def run(self):
        while not self.stop.is_set():
            lock = self.asr.inference_lock if self.asr else None
            if lock and not lock.acquire(timeout=0.5):
                continue
            try:
                self.store.cleanup_audio()
                item = self.store.claim()
                if item is None:
                    # Do not keep the shared ASR lock while idle. Live-ASR
                    # sessions must be able to acquire it between job polls.
                    if lock:
                        lock.release()
                        lock = None
                    self.stop.wait(0.5)
                    continue
                job, payload = item
                try:
                    if payload["type"] == "asr":
                        if not self.asr:
                            raise JobError(503, "asr_unavailable")
                        result = self.asr.generate(job, payload, self.store.audio_path(job),
                            lambda: self.stop.is_set() or self.store.status(job)["state"] == "cancelling")
                    elif payload["type"] == "report":
                        from .report import generate_report_job
                        result = generate_report_job(self.provider, payload,
                            lambda: self.stop.is_set() or self.store.status(job)["state"] == "cancelling",
                            lambda value: self.store.progress(job, value))
                    else:
                        result = self.provider.generate(payload)
                except JobError as exc:
                    self.store.finish(job, error=exc.code)
                except Exception:
                    self.store.finish(job, error="provider_failed")
                else:
                    self.store.finish(job, result=result)
            finally:
                if lock:
                    lock.release()
