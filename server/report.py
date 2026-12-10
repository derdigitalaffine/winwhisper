"""Structured report jobs using the existing Studio prompt/verification pipeline."""
import json
import math
import re
import tempfile
import time

from .jobs import JobError
from .llm import model_id

MAX_BODY = 2 * 1024**2
MAX_RESULT = 8 * 1024**2
KINDS = ("minutes", "results", "chronological", "summary", "tasks", "decisions", "interview")
OPTIONS = {"language", "detail", "focus", "verify", "include_sources"}


def report_model(model):
    return model_id(model) and "cloud" not in model.lower()


def text(value, limit):
    if not isinstance(value, str) or len(value) > limit:
        raise JobError(400, "invalid_report_text")
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise JobError(400, "invalid_report_text") from None
    return value


def validate_report(payload):
    if not isinstance(payload, dict) or set(payload) != {"type", "model", "kind", "options", "project"}:
        raise JobError(400, "invalid_report_payload")
    if payload["type"] != "report" or not report_model(payload["model"]) or payload["kind"] not in KINDS:
        raise JobError(400, "invalid_report_kind_or_model")
    options = payload["options"]
    if (not isinstance(options, dict) or set(options) != OPTIONS or options["language"] not in ("de", "en")
            or options["detail"] not in ("short", "standard", "detailed")
            or type(options["verify"]) is not bool or type(options["include_sources"]) is not bool):
        raise JobError(400, "invalid_report_options")
    text(options["focus"], 1200)
    p = payload["project"]
    if not isinstance(p, dict) or set(p) != {"title", "date", "context", "segments", "speakers", "preliminary"}:
        raise JobError(400, "invalid_report_project")
    for key, limit in (("title", 5000), ("date", 100), ("context", 5000)):
        text(p[key], limit)
    if type(p["preliminary"]) is not bool or not isinstance(p["speakers"], dict) or len(p["speakers"]) > 256:
        raise JobError(400, "invalid_report_project")
    for key, value in p["speakers"].items():
        text(key, 128)
        text(value, 256)
    if not isinstance(p["segments"], list) or not 1 <= len(p["segments"]) <= 10000:
        raise JobError(400, "invalid_report_segments")
    seen, total = set(), 0
    for s in p["segments"]:
        if not isinstance(s, dict) or set(s) != {"id", "start", "end", "speaker", "text"}:
            raise JobError(400, "invalid_report_segment")
        if not isinstance(s["id"], str) or not re.fullmatch(r"s[0-9]{5,8}", s["id"]) or s["id"] in seen:
            raise JobError(400, "invalid_source_id")
        seen.add(s["id"])
        for v in (s["start"], s["end"]):
            if type(v) not in (int, float) or not 0 <= v <= 86400:
                raise JobError(400, "invalid_report_time")
        if s["end"] < s["start"]:
            raise JobError(400, "invalid_report_time")
        text(s["speaker"], 128)
        total += len(text(s["text"], 24000))
    if not total or total > 300000:
        raise JobError(413, "report_text_limit")
    return payload


def generate_report_job(provider, payload, cancelled, progress=lambda _: None, pipeline=None):
    """No client-supplied paths; temporary checkpoints disappear after the job."""
    from whisperx_studio.reports import generate_report, ReportClient

    model = payload["model"]
    deadline = time.monotonic() + 4 * 3600

    def check():
        if cancelled() or time.monotonic() >= deadline:
            raise JobError(409, "report_cancelled_or_timeout")

    class Client(ReportClient):
        def check_model(self, selected):
            check()
            if selected != model or selected not in provider.models():
                raise JobError(409, "report_model_unavailable")
            return provider.request("/api/show", {"model": selected}, timeout=8)

        def request(self, route, payload=None, timeout=8):
            check()
            if route not in ("/api/show", "/api/tags", "/api/generate", "/api/ps"):
                raise JobError(400, "invalid_provider_route")
            return provider.request(route, payload, timeout=timeout)

        def complete(self, selected, system, content, schema):
            check()
            if selected != model:
                raise JobError(400, "model_mismatch")
            qwen = selected.lower().startswith("qwen3:")
            raw = provider.request("/api/chat", {
                "model": selected, "stream": False, "think": False, "keep_alive": "5m",
                "format": schema, "options": {"num_ctx": 8192, "num_predict": 4096,
                    "seed": 42, "temperature": 0.7 if qwen else 0.15,
                    "top_p": 0.8 if qwen else 0.9, "top_k": 20 if qwen else 40, "min_p": 0},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
            }, timeout=900)
            check()
            if raw.get("done_reason") == "length":
                raise RuntimeError("OUTPUT_LIMIT")
            if raw.get("done") is not True:
                raise RuntimeError("Incomplete model response")
            try:
                return json.loads(raw["message"]["content"])
            except (KeyError, TypeError, ValueError):
                raise RuntimeError("INVALID_JSON") from None

    check()
    if model not in provider.models():
        raise JobError(409, "report_model_unavailable")
    client = Client()
    def notify(kind, value):
        check()
        if kind == "progress":
            progress({"phase": "extract", "current": value["current"], "total": value["total"]})
        elif kind == "phase":
            # Never persist arbitrary text emitted by model or pipeline.
            progress({"phase": "verify_or_reduce"})
    try:
        with tempfile.TemporaryDirectory(prefix="ww-report-") as work:
            project = {**payload["project"], "directory": work}
            result = (pipeline or generate_report)(project, model, payload["kind"], payload["options"],
                                                    notify, client=client)
            check()
            wrapped = {"type": "report", "model": model, "report": result}
            if len(json.dumps(wrapped, ensure_ascii=False).encode()) > MAX_RESULT:
                raise JobError(413, "report_result_limit")
            return wrapped
    finally:
        try:
            provider.request("/api/generate", {"model": model, "keep_alive": 0}, timeout=15)
        except Exception:
            pass
