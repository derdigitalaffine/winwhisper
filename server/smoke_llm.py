"""Exercise the local development API with synthetic content only."""
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path


def main():
    port = int(sys.argv[1])
    selected = sys.argv[2] if len(sys.argv) > 2 else ""
    token = Path(".state/discovery.token").read_text().strip()
    base = f"http://127.0.0.1:{port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def request(path, method="GET", body=None, idem=None):
        headers = {"Authorization": "Bearer " + token}
        if idem:
            headers["Idempotency-Key"] = idem
        if body is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(base + path, method=method, headers=headers,
            data=json.dumps(body).encode() if body is not None else None)
        with opener.open(req, timeout=15) as response:
            return json.loads(response.read())

    models = [m["id"] for m in request("/v1/models")["models"] if m["type"] == "llm"]
    if not models:
        raise SystemExit("Kein zugelassenes Modell installiert. Zuerst ./stack.sh pull MODEL.")
    selected = selected or models[0]
    if selected not in models:
        raise SystemExit("Modell ist nicht verfügbar oder nicht freigegeben.")
    job = request("/v1/jobs", "POST", {"type": "llm", "model": selected,
        "text": "Antworte mit genau einem kurzen deutschen Begrüßungssatz. Dies ist ein synthetischer Systemtest."},
        uuid.uuid4().hex)
    route = "/v1/jobs/" + job["id"]
    deadline = time.monotonic() + 240
    last = None
    try:
        while time.monotonic() < deadline:
            status = request(route)
            state = status["state"]
            if state != last:
                print("Status:", state, flush=True)
                last = state
            if state == "succeeded":
                result = request(route + "/result")
                if not result.get("text"):
                    raise SystemExit("Leeres Ergebnis.")
                print("LLM-Test erfolgreich:", result["model"])
                request(route, "DELETE")
                return
            if state in ("failed", "cancelled"):
                request(route, "DELETE")
                raise SystemExit("LLM-Test fehlgeschlagen: " + str(status.get("error")))
            time.sleep(2)
        raise SystemExit("Zeitlimit erreicht; Abbruch angefordert.")
    finally:
        if last not in ("succeeded", "failed", "cancelled"):
            try:
                request(route + "/cancel", "POST")
            except urllib.error.URLError:
                pass


if __name__ == "__main__":
    main()
