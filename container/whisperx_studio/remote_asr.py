"""Explicit remote batch ASR; no proxy, redirect, TLS bypass or local fallback."""
import hashlib
import http.client
import json
import re
import ssl
import struct
import time
import uuid
from urllib.parse import urlsplit

MAX_AUDIO = 44 + 11700 * 32000
MAX_RESPONSE = 16 * 1024**2
MODELS = ("tiny", "base", "small", "medium", "large-v3")
LANGUAGES = ("auto", "de", "en")
JOB_ID = re.compile(r"[a-f0-9]{32}")
SCOPES = {"models:read", "jobs:submit", "jobs:read", "jobs:cancel", "jobs:delete"}


def endpoint(url):
    try:
        p = urlsplit(url)
        port = p.port
        if (p.username is not None or p.password is not None or p.query or p.fragment
                or p.path not in ("", "/") or not p.hostname
                or p.scheme not in ("http", "https")
                or (p.scheme == "http" and p.hostname not in ("127.0.0.1", "::1", "localhost"))):
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Ungültige Serveradresse; HTTPS erforderlich.") from None
    return p.scheme, p.hostname, port


def check_cancel(cancel):
    if cancel.is_set():
        raise InterruptedError()


class RemoteASR:
    def __init__(self, url, token):
        self.scheme, self.host, self.port = endpoint(url)
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", token):
            raise ValueError("Ungültiges Server-Zugriffstoken.")
        self.token = token

    def connection(self, timeout=15):
        if self.scheme == "https":
            return http.client.HTTPSConnection(self.host, self.port, timeout=timeout,
                                               context=ssl.create_default_context())
        return http.client.HTTPConnection(self.host, self.port, timeout=timeout)

    def headers(self):
        return {"Authorization": "Bearer " + self.token, "Accept": "application/json",
                "Connection": "close"}

    @staticmethod
    def response(conn):
        response = conn.getresponse()
        if response.status == 401:
            raise RuntimeError("Server-Zugriffstoken ungültig oder abgelaufen.")
        if response.status == 403:
            raise RuntimeError("Serverberechtigung fehlt.")
        if not 200 <= response.status < 300:
            raise RuntimeError("Serveranfrage fehlgeschlagen (HTTP %d)." % response.status)
        raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise RuntimeError("Serverantwort zu groß.")
        try:
            result = json.loads(raw)
        except (ValueError, UnicodeError):
            raise RuntimeError("Ungültige Serverantwort.") from None
        if not isinstance(result, dict):
            raise RuntimeError("Ungültige Serverantwort.")
        return result

    def request(self, method, route):
        allowed = (method == "GET" and route in ("/v1/me", "/v1/capabilities", "/v1/models")
                   or method == "GET" and re.fullmatch(r"/v1/jobs/[a-f0-9]{32}(?:/result)?", route)
                   or method == "POST" and re.fullmatch(r"/v1/jobs/[a-f0-9]{32}/cancel", route)
                   or method == "DELETE" and re.fullmatch(r"/v1/jobs/[a-f0-9]{32}", route))
        if not allowed:
            raise ValueError("Ungültige Serveranfrage.")
        conn = self.connection()
        try:
            conn.request(method, route, headers=self.headers())
            return self.response(conn)
        except (OSError, http.client.HTTPException):
            raise ConnectionError("Serververbindung fehlgeschlagen; Netzwerk und TLS-Vertrauen prüfen.") from None
        finally:
            conn.close()

    def check_model(self, model):
        me = self.request("GET", "/v1/me")
        caps = self.request("GET", "/v1/capabilities")
        models = self.request("GET", "/v1/models")
        if not re.fullmatch(r"1\.\d+", str(caps.get("api_version", ""))):
            raise RuntimeError("Server-API nicht kompatibel.")
        if not SCOPES <= set(me.get("scopes", [])):
            raise RuntimeError("Für Remote-Transkription fehlen Serverberechtigungen.")
        if not caps.get("features", {}).get("asr") or not any(
                m.get("type") == "asr" and m.get("id") == model for m in models.get("models", [])):
            raise RuntimeError("Gewähltes Whisper-Modell auf dem Server nicht verfügbar.")

    def upload(self, path, model, language, cancel, progress, key):
        size = path.stat().st_size
        if not 44 < size <= MAX_AUDIO:
            raise ValueError("Audiofassung zu groß oder leer (maximal 3h15m).")
        digest = hashlib.sha256()
        with path.open("rb") as audio:
            header = audio.read(44)
            if len(header) != 44 or struct.unpack("<4sI4s4sIHHIIHH4sI", header) != (
                    b"RIFF", size-8, b"WAVE", b"fmt ", 16, 1, 1, 16000, 32000, 2, 16, b"data", size-44):
                raise ValueError("Audiofassung entspricht nicht PCM-WAV mono 16 kHz.")
            digest.update(header)
            for block in iter(lambda: audio.read(256*1024), b""):
                check_cancel(cancel)
                digest.update(block)
            audio.seek(0)
            conn = self.connection(timeout=15)
            try:
                conn.putrequest("POST", "/v1/jobs/asr")
                headers = {**self.headers(), "Content-Type": "audio/wav", "Content-Length": str(size),
                           "X-WW-Model": model, "X-WW-Language": language,
                           "X-WW-SHA256": digest.hexdigest(), "Idempotency-Key": key}
                for name, value in headers.items():
                    conn.putheader(name, value)
                check_cancel(cancel)
                conn.endheaders()
                sent, last = 0, -1
                deadline = time.monotonic() + 600
                for block in iter(lambda: audio.read(256*1024), b""):
                    check_cancel(cancel)
                    if time.monotonic() >= deadline:
                        raise ConnectionError("Zeitlimit für Audioübertragung erreicht.")
                    conn.send(block)
                    sent += len(block)
                    percent = min(100, sent*100//size)
                    if percent != last:
                        progress("Audioübertragung zum KI-Server: %d %%" % percent)
                        last = percent
                return self.response(conn)
            except (OSError, http.client.HTTPException):
                raise ConnectionError("Audioübertragung unterbrochen; Auftragsannahme nicht bestätigt.") from None
            finally:
                conn.close()

    def transcribe(self, path, model, language, cancel, progress, job_notice=lambda _: None,
                   commit=lambda _: None):
        if model not in MODELS or language not in LANGUAGES:
            raise ValueError("Ungültiges Whisper-Modell oder Sprache.")
        check_cancel(cancel)
        self.check_model(model)
        key = uuid.uuid4().hex
        progress("Audiofassung wird zum KI-Server übertragen …")
        # A retry uses the same key; do not silently create a second job.
        try:
            created = self.upload(path, model, language, cancel, progress, key)
        except ConnectionError:
            check_cancel(cancel)
            progress("Übertragung wird mit derselben Auftragskennung erneut versucht …")
            created = self.upload(path, model, language, cancel, progress, key)
        job = created.get("id")
        if not isinstance(job, str) or not JOB_ID.fullmatch(job):
            raise RuntimeError("Ungültige Server-Auftrags-ID.")
        job_notice(job)
        route = "/v1/jobs/" + job
        terminal = False
        committed = False
        succeeded = False
        deadline = time.monotonic() + 4*3600 + 600
        last = None
        try:
            while time.monotonic() < deadline:
                check_cancel(cancel)
                try:
                    state = self.request("GET", route).get("state")
                except ConnectionError:
                    progress("Serververbindung unterbrochen · erneuter Verbindungsversuch …")
                    cancel.wait(5)
                    continue
                if state != last:
                    progress({"queued": "Serverauftrag wartet", "running": "WhisperX transkribiert auf dem Server",
                              "cancelling": "Serverauftrag wird abgebrochen"}.get(state, "Serverauftrag wird geprüft"))
                    last = state
                if state == "succeeded":
                    terminal = succeeded = True
                    try:
                        result = self.request("GET", route + "/result")
                    except ConnectionError:
                        progress("Ergebnisdownload unterbrochen · erneuter Verbindungsversuch …")
                        cancel.wait(5)
                        continue
                    if result.get("type") != "asr" or result.get("model") != model or not isinstance(result.get("segments"), list):
                        raise RuntimeError("Ungültiges Servertranskript.")
                    check_cancel(cancel)
                    commit(result)
                    committed = True
                    return result
                if state in ("failed", "cancelled"):
                    terminal = True
                    raise RuntimeError("Servertranskription fehlgeschlagen oder abgebrochen.")
                if state not in ("queued", "running", "cancelling"):
                    raise RuntimeError("Unbekannter Server-Auftragsstatus.")
                cancel.wait(2)
            raise RuntimeError("Zeitlimit der Servertranskription erreicht.")
        finally:
            # Result is retained locally in memory only. Cleanup is best effort;
            # explicit notice if it cannot be confirmed, not a false success.
            if succeeded and not committed:
                job_notice("Ergebnis nicht lokal gespeichert; bis zum Ablauf auf Server erhalten: " + job)
            else:
                try:
                    self.request("DELETE" if terminal else "POST", route if terminal else route + "/cancel")
                except Exception:
                    job_notice("Bereinigung nicht bestätigt: " + job)
