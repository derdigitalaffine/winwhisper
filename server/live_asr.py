"""Owner-scoped live audio sessions backed by the isolated Whisper live worker."""
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

from .jobs import JobError
from .asr import LANGUAGES, MAX_AUDIO, MODELS

SESSION_ID = re.compile(r"[a-f0-9]{32}")
MAX_CHUNK = 256 * 1024
MAX_EVENTS = 4096
TTL = 3600
MAX_SESSIONS = 64
IDLE_TIMEOUT = 60


def wav_header(pcm_size):
    return struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + pcm_size, b"WAVE",
                       b"fmt ", 16, 1, 1, 16000, 32000, 2, 16, b"data", pcm_size)


class LiveSessions:
    def __init__(self, store, asr):
        self.store, self.asr = store, asr
        self.lock = threading.RLock()
        self.sessions = {}
        self.script = Path(asr.cli).parent / "whisperx_live.py"
        self.closed = threading.Event()
        self.watchdog = threading.Thread(target=self._watch, daemon=True, name="live-asr-watchdog")
        self.watchdog.start()

    def available(self):
        return bool(self.asr and self.script.is_file())

    def _get(self, ident, owner):
        if not SESSION_ID.fullmatch(ident or ""):
            raise JobError(400, "invalid_live_session")
        with self.lock:
            self._purge_locked()
            session = self.sessions.get(ident)
            if not session or session["owner"] != owner:
                raise JobError(404, "live_session_not_found")
            return session

    def _purge_locked(self):
        now = time.time()
        for ident, session in list(self.sessions.items()):
            if session["state"] in ("finished", "failed", "cancelled") and now - session["updated"] > TTL:
                self._delete_locked(ident, session)

    def _watch(self):
        while not self.closed.wait(5):
            with self.lock:
                self._purge_locked()
                sessions = list(self.sessions.items())
            now = time.time()
            for ident, session in sessions:
                with session["session_lock"]:
                    if session["state"] in ("starting", "running") and now - session["last_audio"] > IDLE_TIMEOUT:
                        session["state"] = "stopping"
                        session["stop_file"].touch(mode=0o600, exist_ok=True)
                        session["updated"] = now
                        self._event(session, {"type": "status", "message": "Live-Sitzung wegen fehlendem Audio beendet."})

    def start(self, owner, model, language):
        if not self.available():
            raise JobError(501, "live_asr_unavailable")
        if model not in MODELS or language not in LANGUAGES:
            raise JobError(400, "invalid_live_options")
        if model not in self.asr.models():
            raise JobError(409, "asr_model_unavailable")
        if not self.asr.inference_lock.acquire(blocking=False):
            raise JobError(409, "inference_busy")
        with self.lock:
            self._purge_locked()
            if len(self.sessions) >= MAX_SESSIONS:
                self.asr.inference_lock.release()
                raise JobError(429, "live_session_limit")
        folder = None
        try:
            ident = uuid.uuid4().hex
            folder = Path(tempfile.mkdtemp(prefix="live-", dir=self.store.audio_dir))
            os.chmod(folder, 0o700)
            audio, output = folder / "audio.wav", folder / "output"
            output.mkdir(mode=0o700)
            stop_file = folder / "stop.signal"
            with audio.open("xb") as stream:
                stream.write(wav_header(0))
            device = "gpu" if self.asr.profile == "nvidia" else "cpu"
            command = [sys.executable, "-u", str(self.script), "--audio", str(audio),
                       "--output", str(output), "--stop-file", str(stop_file),
                       "--model", model, "--language", language, "--device", device]
            proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                    errors="replace", bufsize=1, start_new_session=True,
                                    env=dict(os.environ, HF_HUB_DISABLE_TELEMETRY="1",
                                             PYANNOTE_METRICS_ENABLED="0", DO_NOT_TRACK="1"))
        except Exception:
            if folder is not None:
                shutil.rmtree(folder, ignore_errors=True)
            self.asr.inference_lock.release()
            raise JobError(503, "live_worker_unavailable") from None
        session = {"owner": owner, "model": model, "language": language, "folder": folder,
                   "audio": audio, "stop_file": stop_file, "proc": proc, "state": "starting",
                   "seq": 0, "samples": 0, "events": [], "next_event": 0, "segments": [],
                   "error": None, "updated": time.time(), "last_audio": time.time(), "lock_held": True,
                   "session_lock": threading.RLock()}
        with self.lock:
            self._purge_locked()
            self.sessions[ident] = session
        threading.Thread(target=self._read_worker, args=(ident, session), daemon=True,
                         name="live-asr-" + ident[:8]).start()
        return {"id": ident, "state": "starting", "chunk_seconds": 4}

    def _event(self, session, value):
        with session["session_lock"]:
            session["next_event"] += 1
            session["events"].append({"cursor": session["next_event"], **value})
            if len(session["events"]) > MAX_EVENTS:
                session["events"] = session["events"][-MAX_EVENTS:]
            session["updated"] = time.time()

    def _read_worker(self, ident, session):
        try:
            for line in session["proc"].stdout:
                try:
                    event = json.loads(line)
                except (ValueError, TypeError):
                    continue
                kind = event.get("type")
                if kind == "partial":
                    segment = {key: event[key] for key in ("start", "end", "text", "words") if key in event}
                    session["segments"].append(segment)
                    self._event(session, {"type": "partial", "segment": segment})
                elif kind == "ready":
                    session["state"] = "running"
                    self._event(session, {"type": "status", "message": event.get("message", "Live-ASR bereit")})
                elif kind == "diagnostic":
                    self._event(session, {"type": "status", "message": event.get("message", "Live-ASR-Diagnose")})
                elif kind == "error":
                    session["error"] = "live_inference_failed"
                    self._event(session, {"type": "error", "message": "Server-Live-Transkription fehlgeschlagen."})
            code = session["proc"].wait()
            if code == 0:
                session["state"] = "finished"
                self._event(session, {"type": "finished"})
            elif session["state"] != "cancelled":
                session["state"] = "failed"
                session["error"] = session["error"] or "live_inference_failed"
                self._event(session, {"type": "error", "message": "Server-Live-Transkription konnte nicht abgeschlossen werden."})
        finally:
            session["updated"] = time.time()
            shutil.rmtree(session["folder"], ignore_errors=True)
            session["folder"] = None
            if session["lock_held"]:
                session["lock_held"] = False
                self.asr.inference_lock.release()

    def append(self, ident, owner, sequence, raw):
        session = self._get(ident, owner)
        if not raw or len(raw) > MAX_CHUNK or len(raw) % 2:
            raise JobError(413 if len(raw) > MAX_CHUNK else 400, "invalid_live_audio")
        with session["session_lock"]:
            if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence != session["seq"]:
                raise JobError(409, "live_sequence_mismatch")
            if session["state"] in ("finished", "failed", "cancelled") or session["stop_file"].exists():
                raise JobError(409, "live_session_closed")
            if 44 + session["samples"] * 2 + len(raw) > MAX_AUDIO:
                raise JobError(413, "live_audio_too_large")
            with session["audio"].open("r+b") as stream:
                stream.seek(44 + session["samples"] * 2)
                stream.write(raw)
                stream.seek(0)
                stream.write(wav_header(session["samples"] * 2 + len(raw)))
                stream.flush()
            session["samples"] += len(raw) // 2
            session["seq"] += 1
            session["updated"] = time.time()
            session["last_audio"] = session["updated"]
            return {"accepted": sequence, "audio_seconds": session["samples"] / 16000}

    def poll(self, ident, owner, after=0):
        session = self._get(ident, owner)
        if not isinstance(after, int) or after < 0:
            raise JobError(400, "invalid_live_cursor")
        with session["session_lock"]:
            events = [event for event in session["events"] if event["cursor"] > after]
            return {"id": ident, "state": session["state"], "events": events,
                    "next_cursor": session["next_event"], "error": session["error"]}

    def stop(self, ident, owner):
        session = self._get(ident, owner)
        with session["session_lock"]:
            if session["state"] not in ("finished", "failed", "cancelled"):
                session["state"] = "stopping"
                session["stop_file"].touch(mode=0o600, exist_ok=True)
                session["updated"] = time.time()
        return {"id": ident, "state": session["state"]}

    def delete(self, ident, owner):
        session = self._get(ident, owner)
        with self.lock, session["session_lock"]:
            if session["proc"].poll() is None:
                session["state"] = "cancelled"
                session["stop_file"].touch(mode=0o600, exist_ok=True)
                try:
                    session["proc"].terminate()
                    session["proc"].wait(timeout=3)
                except Exception:
                    session["proc"].kill()
            self._delete_locked(ident, session)
        return {"deleted": True}

    def _delete_locked(self, ident, session):
        self.sessions.pop(ident, None)
        if session["lock_held"]:
            session["lock_held"] = False
            self.asr.inference_lock.release()
        if session["folder"] is not None:
            shutil.rmtree(session["folder"], ignore_errors=True)

    def close(self):
        self.closed.set()
        with self.lock:
            entries = list(self.sessions.items())
        for ident, session in entries:
            try:
                self.delete(ident, session["owner"])
            except JobError:
                pass
        self.watchdog.join(timeout=2)
