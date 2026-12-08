"""Client-side transport for the shared structured report pipeline."""
import json
import re
import time
import uuid
import http.client
from .remote_asr import RemoteASR, SCOPES, JOB_ID, check_cancel

MAX_BODY = 2 * 1024**2
OPTIONS = {"language": "de", "detail": "detailed", "focus": "", "verify": True, "include_sources": True}


def report_project(project):
    return {"title": project.get("title", ""), "date": project.get("date", ""),
            "context": project.get("context", ""), "preliminary": bool(project.get("preliminary")),
            "speakers": dict(project.get("speakers", {})),
            "segments": [{k: s[k] for k in ("id", "start", "end", "speaker", "text")}
                         for s in project["segments"]]}


def validated_result(result, project, model, kind, options):
    r = result.get("report")
    if result.get("type") != "report" or result.get("model") != model or not isinstance(r, dict):
        raise ValueError("Ungültiges Server-Auswertungsergebnis.")
    if (r.get("model") != model or r.get("kind") != kind or r.get("options") != options
            or r.get("sources") != project["segments"] or r.get("speakers") != project["speakers"]
            or not isinstance(r.get("markdown"), str) or not isinstance(r.get("items"), list)
            or not isinstance(r.get("prompt_version"), str)
            or not re.fullmatch(r"[a-f0-9]{64}", str(r.get("prompt_hash", "")))):
        raise ValueError("Serverauswertung passt nicht zum übermittelten Transkript.")
    ids = {s["id"] for s in project["segments"]}
    for item in r["items"]:
        if (not isinstance(item, dict) or not isinstance(item.get("text"), str)
                or not isinstance(item.get("sources"), list) or not item["sources"]
                or any(not isinstance(s, str) or s not in ids for s in item["sources"])):
            raise ValueError("Serverauswertung enthält ungültige Fundstellen.")
    return r


class RemoteReport(RemoteASR):
    def check_model(self, model):
        me = self.request("GET", "/v1/me")
        caps = self.request("GET", "/v1/capabilities")
        models = self.request("GET", "/v1/models")
        if not re.fullmatch(r"1\.\d+", str(caps.get("api_version", ""))) or not caps.get("features", {}).get("reports"):
            raise RuntimeError("Server unterstützt strukturierte Auswertungen nicht.")
        if not SCOPES <= set(me.get("scopes", [])):
            raise RuntimeError("Für Remote-Auswertungen fehlen Serverberechtigungen.")
        if not any(m.get("type") == "llm" and m.get("id") == model for m in models.get("models", [])):
            raise RuntimeError("Auswertungsmodell auf dem Server nicht verfügbar.")

    def submit(self, body, key):
        conn = self.connection(timeout=30)
        try:
            conn.request("POST", self.base_path + "/v1/jobs/report", body=body, headers={
                **self.headers(), "Content-Type": "application/json", "Idempotency-Key": key})
            return self.response(conn)
        except (OSError, http.client.HTTPException):
            raise ConnectionError("Server-Auftragsannahme nicht bestätigt.") from None
        finally:
            conn.close()

    def generate(self, project, model, kind, options, cancel, progress, notice, commit):
        check_cancel(cancel)
        self.check_model(model)
        body = json.dumps({"type": "report", "model": model, "kind": kind, "options": options,
                           "project": project}, ensure_ascii=False, allow_nan=False).encode()
        if len(body) > MAX_BODY:
            raise ValueError("Transkript zu groß für Serverauswertung (2 MiB JSON).")
        key = uuid.uuid4().hex
        progress("Transkript wird an den KI-Server übertragen …")
        check_cancel(cancel)
        try:
            created = self.submit(body, key)
        except ConnectionError:
            check_cancel(cancel)
            created = self.submit(body, key)
        job = created.get("id")
        if not isinstance(job, str) or not JOB_ID.fullmatch(job):
            raise RuntimeError("Ungültige Server-Auftrags-ID.")
        notice(job)
        route = "/v1/jobs/" + job
        succeeded = terminal = committed = False
        deadline = time.monotonic() + 4*3600 + 600
        last = None
        try:
            while time.monotonic() < deadline:
                check_cancel(cancel)
                try:
                    state = self.request("GET", route)
                    status = state.get("state")
                    info = state.get("progress") or {}
                    message = "Serverauswertung · " + model
                    if status == "queued":
                        message = "Serverauswertung wartet · " + model
                    elif info.get("phase") == "extract":
                        message += " · Abschnitt %s/%s" % (info.get("current"), info.get("total"))
                    elif info.get("phase") == "verify_or_reduce":
                        message += " · Belegprüfung / Verdichtung"
                    if message != last:
                        progress(message)
                        last = message
                    if status == "succeeded":
                        succeeded = terminal = True
                        r = validated_result(self.request("GET", route + "/result"), project, model, kind, options)
                        check_cancel(cancel)
                        commit(r)
                        committed = True
                        return
                    if status in ("failed", "cancelled"):
                        terminal = True
                        raise RuntimeError("Serverauswertung fehlgeschlagen oder abgebrochen.")
                    if status not in ("queued", "running", "cancelling"):
                        raise RuntimeError("Unbekannter Server-Auftragsstatus.")
                except ConnectionError:
                    progress("Serververbindung unterbrochen · erneuter Verbindungsversuch …")
                    cancel.wait(5)
                    continue
                cancel.wait(2)
            raise RuntimeError("Zeitlimit der Serverauswertung erreicht.")
        finally:
            if succeeded and not committed:
                notice("Ergebnis nicht lokal gespeichert; bis zum Ablauf auf Server erhalten: " + job)
            else:
                try:
                    self.request("DELETE" if terminal else "POST", route if terminal else route + "/cancel")
                except Exception:
                    notice("Bereinigung nicht bestätigt: " + job)
