"""Internal Ollama adapter; no user-supplied URLs, tools or cloud fallback."""
import json
import re
import threading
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


class Worker:
    def __init__(self, store, provider, asr=None):
        self.store = store
        self.provider = provider
        self.asr = asr
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, name="llm-worker", daemon=True)

    def run(self):
        while not self.stop.is_set():
            self.store.cleanup_audio()
            item = self.store.claim()
            if item is None:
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
                # Never store or log exception strings: providers may echo content.
                self.store.finish(job, error="provider_failed")
            else:
                self.store.finish(job, result=result)
