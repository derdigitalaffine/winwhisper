"""Explicit remote batch ASR; no proxy, redirect, TLS bypass or local fallback."""
import hashlib
import http.client
import json
import os
import re
import shutil
import ssl
import subprocess
import struct
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

MAX_AUDIO = 44 + 11700 * 32000
MAX_COMPRESSED_AUDIO = 64 * 1024**2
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
                or p.path.rstrip("/") not in ("", "/winwhisper") or not p.hostname
                or p.scheme not in ("http", "https")
                or (p.scheme == "http" and p.hostname not in ("127.0.0.1", "::1", "localhost"))):
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Ungültige Serveradresse; HTTPS erforderlich.") from None
    return p.scheme, p.hostname, port, p.path.rstrip("/")


def check_cancel(cancel):
    if cancel.is_set():
        raise InterruptedError()


class RemoteASR:
    MODELS = MODELS

    def __init__(self, url, token):
        self.scheme, self.host, self.port, self.base_path = endpoint(url)
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", token):
            raise ValueError("Ungültiges Server-Zugriffstoken.")
        self.token = token

    @staticmethod
    def encode_live_chunk(pcm):
        """Compress one canonical PCM16 chunk to independently decodable Opus."""
        if not isinstance(pcm, (bytes, bytearray)) or not 3200 <= len(pcm) <= 128000 or len(pcm) % 2:
            raise ValueError("Ungültiger Live-Audioabschnitt.")
        try:
            try:
                import imageio_ffmpeg
                ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
            except ImportError:
                ffmpeg = shutil.which("ffmpeg")
            if not ffmpeg:
                raise RuntimeError()
            result = subprocess.run([ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error",
                                     "-f", "s16le", "-ar", "16000", "-ac", "1", "-i", "pipe:0",
                                     "-c:a", "libopus", "-application", "voip", "-b:a", "24k",
                                     "-vbr", "on", "-f", "ogg", "pipe:1"], input=bytes(pcm),
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30, check=True)
            if not 100 <= len(result.stdout) <= 256 * 1024:
                raise RuntimeError()
            return result.stdout
        except Exception:
            raise RuntimeError("Live-Audio konnte lokal nicht mit Opus komprimiert werden.") from None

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
            conn.request(method, self.base_path + route, headers=self.headers())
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

    def upload(self, path, model, language, cancel, progress, key, diarize=False, speaker_count="auto"):
        size = path.stat().st_size
        if not 44 < size <= MAX_COMPRESSED_AUDIO:
            raise ValueError("Audiofassung zu groß oder leer (maximal 3h15m).")
        digest = hashlib.sha256()
        with path.open("rb") as audio:
            for block in iter(lambda: audio.read(256*1024), b""):
                check_cancel(cancel)
                digest.update(block)
            audio.seek(0)
            conn = self.connection(timeout=15)
            try:
                conn.putrequest("POST", self.base_path + "/v1/jobs/asr")
                headers = {**self.headers(), "Content-Type": "audio/ogg; codecs=opus", "Content-Length": str(size),
                           "X-WW-Model": model, "X-WW-Language": language,
                           "X-WW-Diarize": "true" if diarize else "false",
                           "X-WW-Speaker-Count": str(speaker_count),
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

    @staticmethod
    def encode_opus(source, target, cancel, progress):
        """Encode canonical local PCM to a private, bounded Ogg/Opus upload file."""
        source, target = Path(source), Path(target)
        size = source.stat().st_size
        if not 44 < size <= MAX_AUDIO:
            raise ValueError("Audiofassung zu groß oder leer (maximal 3h15m).")
        with source.open("rb") as audio:
            header = audio.read(44)
        if len(header) != 44 or struct.unpack("<4sI4s4sIHHIIHH4sI", header) != (
                b"RIFF", size-8, b"WAVE", b"fmt ", 16, 1, 1, 16000, 32000, 2, 16, b"data", size-44):
            raise ValueError("Audiofassung entspricht nicht PCM-WAV mono 16 kHz.")
        try:
            try:
                import imageio_ffmpeg
                ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
            except ImportError:
                ffmpeg = shutil.which("ffmpeg")
            if not ffmpeg:
                raise RuntimeError()
        except Exception:
            raise RuntimeError("Der lokale Opus-Encoder fehlt. Bitte die Projektlaufzeit reparieren.") from None
        command = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                   "-i", str(source), "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000",
                   "-c:a", "libopus", "-application", "voip", "-b:a", "24k", "-vbr", "on",
                   "-f", "ogg", str(target)]
        progress("Audio wird lokal für die Übertragung komprimiert (Opus, 24 kbit/s) …")
        kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
                  "stderr": subprocess.DEVNULL}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            kwargs["start_new_session"] = True
        try:
            proc = subprocess.Popen(command, **kwargs)
        except OSError:
            raise RuntimeError("Der lokale Opus-Encoder konnte nicht gestartet werden.") from None
        deadline = time.monotonic() + 1800
        while proc.poll() is None:
            if cancel.wait(0.2):
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                raise InterruptedError()
            if time.monotonic() >= deadline:
                proc.kill()
                proc.wait()
                raise TimeoutError("Die lokale Audiokomprimierung dauerte zu lange.")
            if target.exists() and target.stat().st_size > MAX_COMPRESSED_AUDIO:
                proc.kill()
                proc.wait()
                raise ValueError("Komprimierte Audiofassung überschreitet das Serverlimit.")
        if proc.returncode != 0 or not target.is_file() or not 0 < target.stat().st_size <= MAX_COMPRESSED_AUDIO:
            target.unlink(missing_ok=True)
            raise RuntimeError("Audio konnte nicht komprimiert werden.")

    def transcribe(self, path, model, language, cancel, progress, job_notice=lambda _: None,
                   commit=lambda _: None, diarize=False, speaker_count="auto"):
        if model not in MODELS or language not in LANGUAGES:
            raise ValueError("Ungültiges Whisper-Modell oder Sprache.")
        if not isinstance(diarize, bool) or (speaker_count != "auto" and
                (not str(speaker_count).isdigit() or not 1 <= int(speaker_count) <= 15)):
            raise ValueError("Ungültige Sprechertrennungseinstellung.")
        check_cancel(cancel)
        self.check_model(model)
        progress("Audiofassung wird für den KI-Server vorbereitet …")
        # TemporaryDirectory uses a private directory and removes encoded audio on
        # success, failure, cancellation, or process shutdown. Project audio is untouched.
        with tempfile.TemporaryDirectory(prefix="winwhisper-opus-") as temp_dir:
            compressed = Path(temp_dir) / "audio.ogg"
            self.encode_opus(path, compressed, cancel, progress)
            savings = max(0, round((1 - compressed.stat().st_size / path.stat().st_size) * 100))
            progress("Opus-Audio bereit · %d %% weniger Übertragungsdaten" % savings)
            return self._transcribe_compressed(compressed, model, language, cancel, progress,
                                               job_notice, commit, diarize, speaker_count)

    def _transcribe_compressed(self, path, model, language, cancel, progress, job_notice, commit,
                               diarize=False, speaker_count="auto"):
        # A retry uses the same key; do not silently create a second job.
        key = uuid.uuid4().hex
        try:
            created = self.upload(path, model, language, cancel, progress, key, diarize, speaker_count)
        except ConnectionError:
            check_cancel(cancel)
            progress("Übertragung wird mit derselben Auftragskennung erneut versucht …")
            created = self.upload(path, model, language, cancel, progress, key, diarize, speaker_count)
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
