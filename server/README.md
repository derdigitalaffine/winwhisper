# WinWhisper Server – Entwicklungsgerüst

Bezug #10, #11, #12, #24. **Noch kein produktiver Inferenzdienst.**
Der Stack startet einen Discovery-Gateway und Ollama (CPU oder NVIDIA).
WhisperX-Worker, Queue, Auftrags-API, Mandantentrennung und Windows-Anbindung folgen.
Readiness meldet deshalb bewusst 503, Docker-Liveness ist davon getrennt.

## Voraussetzungen
Linux, Docker Engine mit Compose v2 (inkl. up --wait), Python 3, util-linux (flock).
Als normaler Benutzer mit Docker-Zugriff arbeiten. Docker-Zugriff ist privilegiert.
Docker wird nicht ungefragt installiert.
- https://docs.docker.com/engine/install/
- https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html

## Frischen Debian-/Ubuntu-Server vorbereiten

    cd server
    ./install-prerequisites.sh

Das optionale Skript installiert nach Bestätigung Docker aus dem offiziellen
signierten APT-Repository sowie fehlende Host-Werkzeuge. Bereits vorhandene
Installationen werden nicht migriert; bestehende APT-Konfiguration wird nicht
überschrieben. Für bewusst unbeaufsichtigten Betrieb gibt es --yes. Der
Administrator richtet Docker-Zugriff für den Betriebsbenutzer separat ein.
Andere Linux-Distributionen und NVIDIA Container Toolkit werden nach den
verlinkten Herstelleranleitungen eingerichtet.

## Schnellstart

    cd server
    ./bootstrap.sh
    ./stack.sh doctor

Automatische NVIDIA-Erkennung bei registrierter Docker-Runtime, andernfalls CPU.
Explizit: ./bootstrap.sh --profile cpu oder --profile nvidia --port 8765.
--no-start erzeugt nur Konfiguration. Wiederholung erhält Token und Modelle.
NVIDIA muss auf realer Hardware geprüft werden; CDI-only nicht automatisch erkannt.

| Befehl | Wirkung |
|---|---|
| ./stack.sh up | Bauen, starten, Liveness abwarten |
| ./stack.sh status | Containerzustand |
| ./stack.sh doctor | Konfiguration, Discovery und Healthchecks |
| ./stack.sh logs | Gateway-Log |
| ./stack.sh models | Lokaler Ollama-Modellbestand |
| ./stack.sh pull MODEL | Expliziter Modell-Download |
| ./stack.sh restart | Neustart |
| ./stack.sh down | Stoppen, Modellvolume behalten |

Nur Gateway-Port auf 127.0.0.1; kein veröffentlichter Ollama-Port.
Token liegt mit Modus 0600 in .state/discovery.token; nur der SHA-256-Hash
wird in den Gateway gemountet. Kein Token in Logs. Keine automatische
Modellinstallation. Ollama-Cloud deaktiviert; Compose-Netz ist keine
Egress-Firewall. Modelle bleiben im benannten Volume erhalten.
Für Tests vom Arbeitsplatz: ssh -L 8765:127.0.0.1:8765 BENUTZER@SERVER.
Produktiver Zugriff erfordert TLS-Reverse-Proxy, individuelle Authentifizierung,
Limits und Sicherheitsreview. Nicht einfach auf 0.0.0.0 veröffentlichen.

API: GET /health/live (200), /health/ready (503), /v1/capabilities und
/v1/models (Bearer-Token), POST /v1/jobs (501, keine Scheinaufträge).
Keine echten Verwaltungsdaten verwenden. Tests aus Repo-Wurzel:
python3 -m unittest server.test_gateway -v.
