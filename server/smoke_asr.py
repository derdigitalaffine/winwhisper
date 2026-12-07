"""Explicit local ASR integration test using a caller-provided synthetic WAV."""
import hashlib
import http.client
import json
import sys
import time
import uuid
from pathlib import Path
from server.asr import validate_header, MAX_AUDIO, MODELS, LANGUAGES


def main():
    port, filename, model, language = sys.argv[1:]
    port = int(port)
    if model not in MODELS or language not in LANGUAGES:
        raise SystemExit("Ungültiges Modell oder Sprache.")
    token = Path(".state/discovery.token").read_text().strip()
    path = Path(filename)
    if not path.is_file() or path.stat().st_size > MAX_AUDIO:
        raise SystemExit("Test-WAV fehlt oder ist zu groß.")
    size = path.stat().st_size

    def request(method, route, body=None, extra=None, timeout=30):
        headers = {"Authorization": "Bearer " + token, **(extra or {})}
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
        try:
            conn.request(method, route, body=body, headers=headers)
            response = conn.getresponse()
            result = json.loads(response.read(16 * 1024**2))
            if not 200 <= response.status < 300:
                raise RuntimeError(f"HTTP {response.status}: {result.get('code', 'unknown')}")
            return result
        finally:
            conn.close()

    available = request("GET", "/v1/models")["models"]
    if not any(m["id"] == model and m["type"] == "asr" for m in available):
        raise SystemExit("ASR-Modell nicht installiert: ./stack.sh pull-asr " + model)
    with path.open("rb") as audio:
        validate_header(audio.read(44), size)
        audio.seek(0)
        digest = hashlib.file_digest(audio, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else None
        if digest is None:
            sha = hashlib.sha256()
            for chunk in iter(lambda: audio.read(256 * 1024), b""):
                sha.update(chunk)
            digest = sha.hexdigest()
        audio.seek(0)
        job = request("POST", "/v1/jobs/asr", body=audio, extra={
            "Content-Length": str(size), "Content-Type": "audio/wav",
            "X-WW-Model": model, "X-WW-Language": language, "X-WW-SHA256": digest,
            "Idempotency-Key": uuid.uuid4().hex,
        }, timeout=620)
    route = "/v1/jobs/" + job["id"]
    deadline = time.monotonic() + 1800
    last = None
    try:
        while time.monotonic() < deadline:
            status = request("GET", route)
            state = status["state"]
            if state != last:
                print("Status:", state, flush=True)
                last = state
            if state == "succeeded":
                result = request("GET", route + "/result")
                if result.get("type") != "asr" or not isinstance(result.get("segments"), list):
                    raise RuntimeError("Ungültiges Ergebnis.")
                print("ASR-Test erfolgreich. Segmente:", len(result["segments"]))
                request("DELETE", route)
                return
            if state in ("failed", "cancelled"):
                request("DELETE", route)
                raise SystemExit("ASR-Test fehlgeschlagen: " + str(status.get("error")))
            time.sleep(2)
        raise SystemExit("Testzeitlimit erreicht.")
    finally:
        if last not in ("succeeded", "failed", "cancelled"):
            try:
                request("POST", route + "/cancel")
            except Exception:
                print("Abbruch konnte nicht bestätigt werden. Job-ID:", job["id"], file=sys.stderr)


if __name__ == "__main__":
    main()
