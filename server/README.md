# WinWhisper Server – Entwicklungsgerüst

Bezug #10, #11, #12, #24. **Experimenteller LLM-Dienst, kein produktiver Inferenzdienst.**
Der Stack startet einen Discovery-Gateway und Ollama (CPU oder NVIDIA).
Ein optionaler WhisperX-Batch-Worker ist vorhanden. Mandantentrennung und Windows-Anbindung folgen. Eine persistente, begrenzte SQLite-Warteschlange und ein serieller Ollama-Worker ermöglichen erste LLM-Aufträge. Readiness ist 503, bis ein zugelassenes Modell installiert ist.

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
Für den Testbetrieb stehen ein optionaler TLS-Reverse-Proxy und individuelle Tokens bereit. Produktiver Zugriff erfordert zusätzlich Sicherheitsreview und weitere Schutzmaßnahmen. Nicht einfach auf 0.0.0.0 veröffentlichen.

API: GET /health/live, /health/ready, /v1/capabilities, /v1/models und versionierte Job-Endpunkte (siehe unten).
Keine echten Verwaltungsdaten verwenden. Tests aus Repo-Wurzel:
python3 -m unittest server.test_gateway -v.


## Experimentelle LLM-API

Nur Testdaten; individuelle Tokens und optionaler TLS-Proxy sind unten dokumentiert. Keine produktive Sicherheitsfreigabe. Standard-Allowlist: gemma4:e2b und qwen3:14b-q4_K_M. Installiere bewusst eines davon mit ./stack.sh pull gemma4:e2b. Andere Modelle werden mit ./bootstrap.sh --llm-models MODEL,MODEL administrativ freigegeben; bestehende Auswahl bleibt bei Wiederholung erhalten. Der Gateway spricht ausschließlich den internen Ollama-Dienst an.

POST /v1/jobs mit Bearer-Token, Content-Type application/json und eindeutigem Idempotency-Key (16–128 ASCII-Buchstaben/Ziffern/Unterstrich/Bindestrich):

    {"type":"llm","model":"gemma4:e2b","text":"Fasse diesen synthetischen Testtext zusammen."}

GET /v1/jobs/{id} liefert Status; GET /v1/jobs/{id}/result das Ergebnis (nur succeeded). POST /v1/jobs/{id}/cancel bricht wartende Jobs sofort ab. Laufende Jobs werden cancelling, ihre Ergebnisse werden verworfen; der Worker bleibt belegt, bis Ollama antwortet oder der Request fehlschlägt. DELETE /v1/jobs/{id} löscht abgeschlossene Jobs. Die Idempotenz gilt bis zur Löschung bzw. Ablauf der Aufbewahrung. Keine garantierte physische Löschung auf SSD/Backups. Jobdaten liegen unter .state/jobs, nicht sichern, nur synthetische Daten verwenden. Nach Neustart bleiben wartende Jobs erhalten; unterbrochene laufende Jobs werden als fehlgeschlagen bzw. abgebrochen markiert. Limits: 24.000 Zeichen, 16 aktive und 128 gespeicherte Aufträge, Resultate max. 1h. Kein Streaming und keine Report-Quellvalidierung. ASR ist separat aktivierbar. Vollständige Produktionsanforderungen verbleiben in #12–18.

Für einen echten lokalen Inferenztest (nur synthetischer Text): ./stack.sh test-llm gemma4:e2b. Der Test wartet auf den Status, prüft das Resultat und löscht den abgeschlossenen Testjob.


## Experimentelle Batch-Spracherkennung

Optional aktivieren (mehrere GB Image/Modelle, bis zu 12 GiB Container-RAM):

    ./bootstrap.sh --profile cpu --asr
    ./stack.sh pull-asr small
    ./stack.sh doctor

NVIDIA: --profile nvidia --asr. Dasselbe gepinnte WhisperX-/CUDA-Image wie die bestehende Engine wird separat gebaut; CPU nutzt explizit CPU. GPU-Modus fordert CUDA ausdrücklich an. Modellcache .state/asr-models bleibt erhalten. Der Modell-Download ist explizit; Alignment/VAD können beim ersten Auftrag weitere Modellressourcen von upstream laden. Keine Nutzdaten an Modellanbieter übertragen; Netzwerkisolation vor Produktion gesondert absichern. ASR und LLM werden seriell ausgeführt, Ollama-Modelle vor ASR auf NVIDIA entladen. Keine direkte öffentliche Inferenz oder produktive TLS-Freigabe.

POST /v1/jobs/asr: Bearer-Token, Idempotency-Key, Content-Length, X-WW-Model (tiny/base/small/medium/large-v3), X-WW-Language (auto/de/en), X-WW-SHA256 (klein geschriebener SHA-256 des gesamten Bodys). Der Client kodiert das lokal bearbeitete, kanonische Mono-16-kHz-Audio mit ffmpeg/libopus als Ogg/Opus, mono, 24 kbit/s VBR (`Content-Type: audio/ogg; codecs=opus`). Maximal 64 MiB Upload und 3h15m dekodierte Dauer. Upload und Hashprüfung bleiben gestreamt; der Server prüft Opus-Metadaten, dekodiert ohne Shell in begrenzten temporären Speicher zum kanonischen 16-bit-PCM-WAV und verwirft ungültige, überlange oder abgeschnittene Audios. Das Original bleibt am Client. Für frühere API-Clients wird `audio/wav` weiterhin akzeptiert. Dateien werden serverseitig benannt und nach Abschluss/Abbruch entfernt. 2 GiB Audioquota; kein resumable Upload in dieser Vorschau. GET /v1/jobs/{id} und /result wie LLM, Ergebnis enthält normalisierte Segment-IDs, Start/Ende in Sekunden, Text und UNBEKANNT als Sprecher.

Live-ASR: `POST /v1/live` mit JSON `{model,language}` eröffnet eine owner-gebundene Sitzung. Der Client kodiert viersekündige PCM-Blöcke unabhängig mit Opus VBR (24 kbit/s) und sendet sie geordnet an `POST /v1/live/{id}/audio` als `audio/ogg; codecs=opus` mit `X-WW-Sequence`. Der Server prüft/dekodiert jeden Block in begrenzten temporären Dateien und hängt PCM nur an die sitzungseigene Aufnahme an. `GET /v1/live/{id}?after=N` liefert vorläufige Abschnitte und Statusereignisse; `POST /v1/live/{id}/stop` verarbeitet den letzten Abschnitt, `DELETE` bricht ab und löscht. Nur eine Inferenz (Batch oder Live) belegt gleichzeitig den ASR-Worker; ein abgebrochener Client wird nach 60 Sekunden ohne Audio beendet. Die Audioaufnahme bleibt clientseitig erhalten; der Server entfernt seine temporäre Kopie nach Ende der Sitzung und bereinigt zurückgelassene Live-Verzeichnisse beim Neustart. Sprechertrennung und Wortausrichtung bleiben im Live-Text vorläufig.

Test mit selbst erzeugtem, synthetischem Sprach-WAV (keine echten Verwaltungsdaten): ./stack.sh test-asr TEST.wav small de. Der Befehl überträgt die Datei gestreamt, wartet auf den Status, prüft das Resultat und löscht den Testjob. Für das kanonische WAV kann eine eigene synthetische Sprachdatei mit ffmpeg auf PCM mono 16 kHz umgewandelt werden; der Header muss exakt 44 Byte lang sein. Der Test zeigt keine Transkriptinhalte an.


## Individuelle Zugriffstokens (Entwicklungsvorschau)

Nach erneutem Bootstrap: ./stack.sh tokens issue arbeitsplatz-01 --days 90
Der JSON-Ausgabewert token wird nur einmal ausgegeben. Sicher an den vorgesehenen Client übertragen; nicht in Logs oder Projektdateien kopieren. Die Registry enthält nur SHA-256-Hashes, stabile zufällige Eigentümer-IDs, Scopes und Ablaufdaten. ./stack.sh tokens list gibt keine Hashes/Tokens aus. ./stack.sh tokens rotate KEY_ID --days 90 ersetzt das Token bei unveränderter Auftragszuordnung; ./stack.sh tokens revoke KEY_ID widerruft es sofort für neue Requests. Bereits angenommene Jobs werden durch Widerruf nicht automatisch abgebrochen. Scopes: models:read, jobs:submit, jobs:read, jobs:cancel, jobs:delete. --scopes erlaubt Teilmengen. GET /v1/me zeigt eigene ID und Scopes. Fremde Aufträge liefern 404, Idempotenz ist pro Eigentümer getrennt, neue individuelle Konten max. vier aktive Jobs. Das bisherige lokale Bootstrap-Token besitzt ausschließlich seine eigenen alten Jobs, keine fremden Jobs. Keine Organisations-/SSO-Funktion und noch keine produktive Freigabe.


## Optionaler HTTPS-Reverse-Proxy

Ein vorhandenes, für den vorgesehenen DNS-Namen gültiges TLS-Zertifikat mit vollständiger Kette und unverschlüsseltem privatem Schlüssel kann bewusst eingebunden werden:

    ./configure-tls.sh --cert /pfad/fullchain.pem --key /pfad/privkey.pem
    ./stack.sh tls-up

Standardbindung 127.0.0.1:8443. Für einen internen Testserver kann der Administrator mit --bind 192.0.2.10 (Beispieladresse, ersetzen) und --port 8443 eine konkrete Schnittstelle wählen. Firewall, Zertifikatsvertrauen und Hostnamenprüfung sind Betreiberaufgaben. Keine automatische Zertifikatsausstellung, kein Abschalten der Verifikation. TLS 1.2/1.3, kein HTTP-Redirect, Stream-Weiterleitung und Größen-/Verbindungslimits; der bisherige HTTP-Port bleibt nur auf Loopback für lokale Diagnose. Zertifikat und Schlüssel werden privat gespeichert, nie in Git oder Containerumgebungsvariablen übernommen. Rotation durch erneutes configure-tls.sh und stack.sh tls-up. tls-down stoppt den Proxy; stack.sh up aktiviert ihn bei vorhandener Konfiguration erneut. Die nginx-Limits sind IP-basiert, nicht nutzerbezogen. Für produktive Nutzung fehlen weitere Schutzmaßnahmen, Sicherheitsreview und reale Inferenztests.

### Bestehendes `llm.bachberg.de` nutzen

Wenn auf dem Host bereits nginx TLS terminiert, den Stack nur an `127.0.0.1:8765` binden und `nginx.llm-location.conf` in den TLS-`server`-Block einfügen. Der Client verwendet dann `https://llm.bachberg.de/winwhisper`; nginx entfernt das Präfix vor der Weiterleitung. `proxy_request_buffering off` hält die Audioübertragung gestreamt, das Limit 64 MiB entspricht dem Ogg/Opus Uploadlimit. Nach `nginx -t` nginx kontrolliert neu laden. Den Gateway-Port 8765 nie öffentlich binden oder freigeben. Vorhandene andere Ports/Container nicht für diese Einrichtung umkonfigurieren.

## Strukturierte Auswertungen
POST /v1/jobs/report verwendet dieselbe Report-Pipeline wie Studio (sieben Arten, Chunking, Quellenprüfung, Modelloptionen, Reduktion und Rücknahmen). Nur Transkript, Sprecheralias, Titel, Datum und Kontext; keine Audio-/Dateipfade. Maximal 300.000 Textzeichen, 10.000 Segmente, 2 MiB JSON, 8 MiB Resultat. Gemma/Qwen aus der administrativen Allowlist. Temporäre Checkpoints im Container-tmpfs; keine Wiederaufnahme nach Prozessabsturz. Fortschritt über Jobstatus, Löschung nach lokaler Speicherung. Abbruch zwischen Modellaufrufen; laufender Ollama-Request kann bis zu seiner Rückkehr weiterlaufen. Keine produktive Freigabe.

## Lokales Web-Administrationsportal

    ./stack.sh admin

Im Browser http://127.0.0.1:8790 öffnen. Das separate Admin-Token steht in `.state/admin.token` (0600), nicht im Log. Der Prozess läuft bewusst als Installationsbenutzer auf dem Host im Vordergrund, nicht mit Docker-Socket im Gateway. Zugriff ausschließlich auf Loopback, bei Fernzugriff `ssh -L 8790:127.0.0.1:8790 BENUTZER@SERVER`. Keine öffentliche Freigabe. Optional `--port 8791` (Tunnel und Browserport entsprechend identisch setzen). Admin-Token nur im Browser-Arbeitsspeicher; keine Cookies/LocalStorage. Host-/Origin-Prüfung, CSP, keine CORS-Freigabe. Normale Client-Tokens funktionieren nicht. Zur Rotation Portal stoppen, `.state/admin.token` löschen, neu starten. Anzeigen: Queue-Metadaten ohne Inhalte, Modelle, Compose-Status, Speicher, NVIDIA-Messwerte falls vorhanden. Token ausstellen, rotieren, widerrufen; Modell-Downloads aus vorhandener Allowlist, nur ein Download gleichzeitig im Portal. Keine Modelllöschung oder freie Konfigurations-/Shelländerung im Browser; dafür bestehende CLI. Modell-Downloads können parallel zu Jobs laufen und Ressourcen beanspruchen; nur im Wartungsfenster starten. Beim Stoppen der Konsole können bereits gestartete Docker-Downloads weiterlaufen. Keine produktive Sicherheitsfreigabe.

Das Dashboard aktualisiert sich optional alle 15 Sekunden (nur im sichtbaren Browser-Tab). Bei Abmeldung wird das Admin-Token aus dem JavaScript-Arbeitsspeicher entfernt; ausgestellte Tokens werden nur einmal angezeigt.

## OpenWebUI als Textmodell-Backend

Der Gateway kann seine Textmodelle aus der OpenWebUI-API beziehen. In OpenWebUI dafür einen eigenen Benutzer in eine Gruppe aufnehmen, die ausschließlich die benötigten Textmodelle freigibt, und einen API-Schlüssel für diesen Benutzer erzeugen. Das Zugangsdokument muss eine einzelne Zeile `API-Schlüssel: …` enthalten. Anschließend auf dem Server:

    cd server
    ./configure-openwebui.sh /sicherer/pfad/WinWhisper-Serverzugang.txt

Das Skript speichert den Schlüssel unter `.state/openwebui.api_key` mit Modus 0600, setzt die feste HTTPS-API `https://llm.bachberg.de` und begrenzt den Gateway auf die 14 konfigurierten Textmodelle. Der Schlüssel wird als Compose-Secret in den Gateway gemountet, nicht in `.env`, Container-Umgebungswerten oder Logs gespeichert. Die OpenWebUI-Verbindung prüft TLS-Zertifikate, folgt keinen Redirects und akzeptiert ausschließlich die feste API. Audioverarbeitung und WinWhisper-Auftragstokens bleiben getrennt. Zur Rückkehr zum lokalen Ollama-Backend `.env`-Wert `WW_OPENWEBUI_API_KEY_FILE` leeren und `WW_LLM_MODELS` passend setzen; das API-Secret anschließend in OpenWebUI widerrufen und die Hostdatei sicher entfernen.

Der OpenWebUI-Schlüssel ist ein serverseitiges Geheimnis. Auf Windows/Linux-Clients verbleibt ausschließlich das separat ausgestellte, eingeschränkte WinWhisper-Token. Die lokale WhisperX-App kann Transkription und Auswertung unabhängig auf „Lokal“ oder „Server“ schalten; der Servermodus lädt die freigegebenen LLM-IDs aus `/v1/models`.
