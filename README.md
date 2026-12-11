# WinWhisper Studio

**Von Verwaltungen für Verwaltungen entwickelt.** WinWhisper Studio ist eine lokale
Anwendung zum Aufnehmen, Transkribieren und Dokumentieren von Besprechungen, Interviews,
Rats- und Ausschusssitzungen sowie persönlichen Notizen. Entwickelt von **Dominik Tröster,
Verbandsgemeinde Otterbach-Otterberg**.

**Open Source für alle:** Der Projektcode ist unter der [MIT-Lizenz](LICENSE)
veröffentlicht. WhisperX, Ollama, Docker und die heruntergeladenen Sprachmodelle sind
separate Projekte und gelten unter ihren jeweiligen Lizenzen beziehungsweise
Nutzungsbedingungen.

## Was die Anwendung kann

- Audio direkt unter Windows aufnehmen oder Audio- und Videodateien importieren.
- Aufnahmen als Waveform ansehen, anhören, zoomen, Anfang oder Ende kürzen und markierte
  Bereiche entfernen. Änderungen bleiben umkehrbar; die Quelldatei wird nicht überschrieben.
- Deutsch und Englisch transkribieren und Abschnitte sowie Sprecherzuordnungen korrigieren.
- Bei Bedarf bis zu 15 Sprecher unterscheiden. Die Diarisierung benötigt eine eigene
  Freigabe für das pyannote-Modell und einen persönlichen Hugging-Face-Lesetoken.
- Ausgewählte Auswertungen einzeln erstellen: ausführliches Protokoll, Zusammenfassung,
  Aufgabenliste mit belegter Sprecherzuordnung, Beschlüsse und Abstimmungen, Themen,
  offene Fragen oder Interviewauswertung.
- Markdown-Protokolle und Auswertungen speichern.

Die Aufnahme ist auf drei Stunden und 15 Minuten begrenzt. Die Auswertungen nutzen lokal
installiertes Gemma und Qwen. Sie können Fehler machen; Ergebnisse und Sprecherzuordnungen
sollten vor der Verwendung geprüft werden.

## Installation unter Windows

1. Öffne [GitHub Releases](https://github.com/derdigitalaffine/winwhisper/releases)
   und lade das neueste signaturunabhängige Windows-x64-Setup und die zugehörige
   SHA-256-Prüfsumme herunter. Die Releases werden nur nach erfolgreichem Windows-Build
   automatisiert aus `main` veröffentlicht.
2. Starte `WinWhisper-Studio-1.0.5-Setup-x64.exe` (oder die entsprechend neuere Version).
3. Beim ersten Start öffnet sich der Einrichtungsassistent. **Windows nativ** ist der
   empfohlene Standard und benötigt weder WSL noch Docker Desktop. WinWhisper richtet eine
   eigene Python-3.12-Umgebung im Benutzer-Arbeitsordner ein. Fehlt Python 3.12 x64, versucht
   die App die Benutzerinstallation über `winget`.
4. Ollama ist nur für Protokolle und andere Auswertungen nötig. Aufnahme und WhisperX-
   Transkription funktionieren ohne Ollama. Im Assistenten kann Ollama optional als native
   Windows-Anwendung für den aktuellen Benutzer installiert werden.

Die native Laufzeit installiert WhisperX in einer isolierten virtuellen Python-Umgebung
innerhalb des WinWhisper-Arbeitsordners. Eine abgebrochene Einrichtung lässt sich über
**Windows-Laufzeit einrichten / reparieren** erneut ausführen; erst eine vollständig
installierte und geprüfte Umgebung wird als betriebsbereit markiert. FFmpeg wird über
ein Python-Paket bereitgestellt;
eine systemweite FFmpeg-Installation ist nicht erforderlich. Sprachmodelle werden erst bei
Bedarf lokal heruntergeladen. Die erste Einrichtung benötigt mehrere Gigabyte freien
Speicher und eine Internetverbindung.

Bei `Automatisch` prüft WinWhisper zuerst, ob eine NVIDIA-GPU vorhanden ist. Die CUDA-
Laufzeit wird anschließend mit PyTorch **und** CTranslate2 getestet. Wenn der GPU-Test
scheitert, bleibt der Automatikmodus auf CPU nutzbar. `NVIDIA-GPU erforderlich` behandelt
einen fehlgeschlagenen GPU-Test dagegen als Fehler. Eine NVIDIA-GPU ist nicht erforderlich.

### Live-GPU-Diagnose

Unter **Einrichtung → GPU-Diagnose · Live-Auslastung und KI-Beschleunigung** werden
bei geöffnetem Diagnosebereich alle fünf Sekunden die NVIDIA-GPU, aktueller VRAM-
Verbrauch, Treiber und GPU-Auslastung angezeigt. Außerdem testet WinWhisper, ob
die verwaltete WhisperX-Python-Umgebung CUDA über **PyTorch und CTranslate2**
wirklich verwenden kann. Die Transkriptionseinstellung (`Automatisch`, `GPU`,
`CPU`) wird getrennt vom Installationsmodus ausgewiesen.

Der lokale Ollama-Dienst wird über `127.0.0.1:11435/api/ps` abgefragt (im
Docker-Modus im Container). Geladene Modelle zeigen ihren GPU-Speicheranteil;
`CPU`/ `GPU`/ `gemischt` wird **aus der Modell-Speicherverteilung geschätzt**,
nicht aus der gemessenen Rechenzeit. Ein nicht geladenes Modell wird nicht
fälschlich als CPU-Modell dargestellt. GPU-Last von `nvidia-smi` gilt für das
**gesamte System** und ist allein kein Nachweis, dass WhisperX auf der GPU
rechnet. Die Diagnose nutzt keine externe Telemetrie und startet keine
Modell-Downloads. Für einen aussagekräftigen Test eine Transkription beziehungsweise
Auswertung ausführen, während der Diagnosebereich geöffnet ist.

### Docker / WSL 2 als Kompatibilitätsmodus

Der bisherige Docker-Pfad bleibt verfügbar, ist aber nicht mehr der Standard. Im
Einrichtungsassistenten kann unter **Lokale Laufzeit** auf `Docker / WSL 2 · erweitert`
gewechselt werden. Dieser Modus benötigt weiterhin WSL 2, Docker Desktop und Linux-
Container. Nachdem Docker Desktop gestartet wurde, baut **Docker-Laufzeit einrichten**
das WhisperX-/Ollama-Image bei Bedarf und prüft die gewählte CPU-/GPU-Konfiguration.
Er ist als Rückfalloption gedacht, falls die native Windows-Laufzeit auf einem
bestimmten Rechner nicht eingesetzt werden kann.

Die Anwendung veröffentlicht in keinem Modus einen Whisper-Port im Windows-Netzwerk.
Aufnahmen und Transkripte werden nicht zur Verarbeitung an einen externen Dienst gesendet.
Im nativen Modus startet WinWhisper Ollama – sofern installiert – lokal für die
Auswertungsfunktionen. Internet wird für die Ersteinrichtung, Modell-Downloads und
gegebenenfalls noch fehlende Sprach- oder Ausrichtungsmodelle benötigt.

## Einen Windows-Build erstellen

Ein erfolgreicher Lauf des GitHub-Actions-Workflows erstellt das x64-Setup automatisch
bei einem Push auf `main`. Nach erfolgreichem Build werden Installer und SHA-256-Datei
in einem versionierten [GitHub Release](https://github.com/derdigitalaffine/winwhisper/releases)
veröffentlicht. Pull Requests führen denselben Windows-Test- und Buildpfad ohne Veröffentlichung
aus. Ein Build kann außerdem manuell über **Actions → Windows installer → Run workflow**
gestartet werden; bei manuellen Läufen bleibt es bei dem Build-Artefakt.

Alternativ lässt sich das Setup auf Windows 11 x64 lokal bauen:

```powershell
.\Windows-Setup-bauen.cmd
```

**Ohne vorheriges Klonen:** Öffne PowerShell im Zielordner und führe diese einzelne
Zeile aus. Sie lädt das Skript direkt aus dem Repository, lädt den Quellcode temporär
herunter, prüft ihn, baut das Setup und legt Setup samt Prüfsumme im aktuellen Ordner ab:

```powershell
irm https://raw.githubusercontent.com/derdigitalaffine/winwhisper/main/Build-WinWhisper.ps1 | iex
```

Das Skript benötigt Windows x64 und eine Internetverbindung. Wenn Node.js 22 oder neuer
fehlt, versucht es die Installation über winget; dabei kann ein Installationsdialog
erscheinen. Der temporäre Quellcode und die Build-Abhängigkeiten werden nach dem Build
entfernt. Vor dem Packaging laufen die JavaScript-Unit-Tests und die Quellstrukturprüfung.

Voraussetzungen für den Build: Node.js 22 oder neuer, npm, Windows x64 und eine
Internetverbindung für die Build-Abhängigkeiten. Das Ergebnis liegt in `dist/`. Die
Setup-Datei ist ohne ein Signaturzertifikat unsigniert.

Der App-Build ist vom Bau beziehungsweise Download der KI-Laufzeit getrennt. Die native
Python-Umgebung, WhisperX und Modelle werden erst beim Einrichten auf dem Zielrechner
installiert. Dadurch bleibt das eigentliche Windows-Setup klein. Der optionale Docker-Modus
erstellt sein Image ebenfalls erst auf dem Zielrechner.

## Entwicklung

```sh
npm ci
npm test
npm run verify:source
npm start
```

Das Windows-Setup lässt sich auf Windows mit `npm run dist:win` erstellen. Die native und
Docker-basierte KI-Engine liegen in `container/`, die Windows-Oberfläche in `desktop/` und
die Systemeinrichtung unter `scripts/`. Projekt-, Aufnahme- und Modelldaten bleiben im
lokalen Windows-Arbeitsordner der Anwendung.

## Windows-Kompatibilität (November 2026)

Zielplattform ist **Windows 11 x64**, einschließlich **26H2**. Der CI-Installer wird
auf `windows-latest` (GitHub-gehosteter Windows-Server-Runner) gebaut und getestet;
das ist **kein vollständiger Windows-11-26H2-Hardwaretest**. Deshalb gehören
Mikrofonfreigabe, geschützte Unternehmensrechner, CUDA-Treiber, größere Downloads
und die tatsächliche Installation auf Windows 11 weiterhin zur Freigabeabnahme.

## Prüfstand

Die plattformübergreifenden Softwareprüfungen decken Desktop-Runtime, IPC, Aufnahme,
Dateizugriff und die Auswahl zwischen nativer Windows- und Docker-Laufzeit ab. Der
GitHub-Actions-Build läuft auf einem Windows-Runner. Eine vollständige Abnahme auf einem
repräsentativen Verwaltungs-PC sollte zusätzlich CPU-Transkription, NVIDIA-GPU,
mehrstündige Aufnahme, Ollama-Auswertungen, Sprechertrennung sowie den Docker-Fallback
umfassen. Siehe [Prüfbericht](validation/Pruefbericht.md) und
[Windows-Abnahme](docs/Windows-Abnahme.md).

## Lizenz und Urheber

Copyright © 2026 Dominik Tröster, Verbandsgemeinde Otterbach-Otterberg.

Der hier enthaltene Projektcode wird unter der MIT-Lizenz angeboten. Die eingebundenen
und heruntergeladenen Drittprojekte sowie Sprachmodelle bleiben ihren eigenen Lizenzen,
Modellkarten und Nutzungsbedingungen unterstellt.

### NVIDIA-GPU und Performance ab v1.0.3

Im Automatikmodus prüft jeder Transkriptionsprozess CUDA erneut. Windows lädt die
DLLs aus der verwalteten Python-Umgebung; ein systemweites CUDA Toolkit ist dafür
nicht erforderlich. NVIDIA-Treiber müssen zur installierten PyTorch-CUDA-12.8-
Laufzeit und zur Grafikkarte passen. Alte CPU-Installationen aus v1.0.2 werden bei
erkannter NVIDIA-Karte beim ersten Start automatisch repariert (Paketdownload).
Eine in v1.0.3 ausdrücklich eingerichtete CPU-Laufzeit wird nicht umgestellt.

Das Auftragsprotokoll zeigt Gerät, Rechenmodus, Batchgröße und Grund der Auswahl,
zum Beispiel `cuda · float16 · Batch 2` bei wenig freiem VRAM. Die lokale
WhisperX-CLI erhält nur Rechenmodi, die sie und CTranslate2 unterstützen.
GPU-Speicherfehler führen zunächst zu einem neuen Versuch mit Batch 1 und `int8`,
falls unterstützt; nur im Automatikmodus folgt danach ein sichtbarer CPU-Fallback.
Die direkte Live-Transkription kann weiterhin `int8_float16` verwenden. Modellzugriffs- und Audiofehler werden separat gemeldet.
Die erste Modellladung und die Wortausrichtung/Sprechertrennung benötigen weiterhin
Zeit; eine konkrete Beschleunigungsrate hängt von Hardware und Audio ab.

WhisperX und Ollama haben getrennte GPU-Laufzeiten. Unter **Einrichtung → GPU-Diagnose**
sieht man CUDA-Prüfung und geladene Ollama-Modelle. Das lokale
`logs/ollama-native.log` enthält Ollamas eigene GPU-Erkennung. Geerbte
`CUDA_VISIBLE_DEVICES`-/`OLLAMA_LLM_LIBRARY`-Einstellungen bleiben erhalten und werden
im App-Protokoll genannt. Ein großes Modell oder sein Kontext kann den verfügbaren
VRAM überschreiten und deshalb CPU/GPU-Hybridverarbeitung auslösen. Ollama wählt die
GPU selbst; die App erzwingt keine unpassende CUDA-Backend-Version oder Layeranzahl.

Technische Grundlagen: [faster-whisper CUDA-Anforderungen](https://github.com/SYSTRAN/faster-whisper#gpu)
und [Ollama GPU-Unterstützung](https://docs.ollama.com/gpu).

### Geführter Schnellstart unter Windows

Nach der Installation der Windows-EXE öffnet WinWhisper bei fehlender Laufzeit den Einrichtungsdialog. Wähle das gewünschte Whisper-Modell (Small ist der Standard) und klicke **Automatisch einrichten**. Der Schnellstart richtet Python und WhisperX ein, erkennt NVIDIA automatisch mit CPU-Fallback und lädt danach das ausgewählte Modell. Bereits geprüfte Komponenten werden nicht erneut eingerichtet. Internet und mehrere GB freier Speicher sind erforderlich. Der Fortschritt wird anhand realer Schritte und im Einrichtungsprotokoll angezeigt. Ein laufender Modell-Download lässt sich abbrechen; beim erneuten Start werden vorhandene Komponenten wiederverwendet. Ein Fehler bleibt sichtbar und die Einrichtung kann erneut versucht werden. Docker/WSL, manuelle CPU-/GPU-Auswahl, Reparatur, Ollama und weitere Modelle sind unter **Erweiterte Einrichtung und Reparatur** erreichbar. Aufnahmen und Transkriptionen bleiben lokal.


## Zentraler KI-Server (Entwicklung)

Das [Docker-Compose-Servergerüst](server/README.md) kann separat unter Linux eingerichtet werden. Eine experimentelle lokale LLM-Job-API und optionaler WhisperX-Batchbetrieb sind verfügbar; Windows-Anbindung für Batch-ASR und strukturierte Auswertungen ist als Vorschau verfügbar. Kein produktiver Einsatz. Roadmap: #10.

Die Windows-Einrichtung enthält eine Vorschau für zentrale KI-Serverprofile mit Verbindungstest und verschlüsselter Tokenablage. Die Modelle werden abgefragt; experimentelle Remote-Batch-Transkription ist ausdrücklich wählbar. HTTPS ist außerhalb von Loopback zwingend; Zertifikate müssen im System vertrauenswürdig sein. Lokale Projekte und KI-Verarbeitung bleiben unverändert.

Der optionale LLM-Testauftrag sendet nach ausdrücklicher Bestätigung ausschließlich einen synthetischen Testtext, fragt den Jobstatus ab, prüft das Ergebnis und löscht den Testjob. Es werden keine Projektdaten übertragen.

Experimentelle Remote-Transkription: lokale native Projektlaufzeit starten, Aufnahme öffnen, Serverprofil speichern, gewünschtes Whisper-Modell und Sprache in den Transkriptionseinstellungen wählen (Sprechertrennung aus). In Einrichtung → Zentraler KI-Server → Aktuelle Aufnahme auf Server transkribieren. Die App bestätigt Ziel und Übertragung, rendert nur die geschnittene PCM-Fassung, prüft Modell/Rechte, überträgt gestreamt mit SHA-256 und übernimmt validierte Zeitmarken ins lokale Projekt. Keine automatische Übertragung oder lokaler Fallback. Windows-Python verwendet die Systemzertifikate; Docker-Client, Live-ASR und Sprechertrennung noch nicht unterstützt. Kein persistentes Remote-Jobhandle; bei App-Absturz kann ein Serverjob weiterlaufen. Nur freigegebene synthetische Testdaten.

**Schlanker Serverbetrieb (Windows-Vorschau):** Einrichtung → Erweiterte Einrichtung → Lokale Laufzeit → Zentraler Server · schlanke Projektlaufzeit → Projektlaufzeit einrichten. Eine getrennte Python-3.12-Umgebung installiert ausschließlich NumPy und imageio-ffmpeg, keine WhisperX-/PyTorch-/CUDA-/Ollama-Abhängigkeiten. Aufnahme, Dateimport, Schnitt, Projektbearbeitung und Exporte bleiben verfügbar; Remote-ASR wird über das gespeicherte Serverprofil ausdrücklich gestartet. Kein automatischer KI-Fallback. Lokale KI ist in diesem Modus nicht verfügbar; Remote-Berichte werden über den Auswertungsdialog gestartet. Python/FFmpeg bleiben lokale Voraussetzungen; kein vollständig Python-freier Client. Bestehende native Laufzeit bleibt unangetastet.

Das ASR-Resultat wird erst nach erfolgreicher lokaler Projektübernahme serverseitig gelöscht. Bei einem Speicherfehler bleibt es bis zum Server-TTL erhalten; ein automatisches Wiederanfügen nach App-Neustart ist noch nicht implementiert.

Serverauswertungen: im bestehenden Auswertungsdialog unter Ausführungsort ein gespeichertes Serverprofil auswählen, Protokollart, Modell(e) und Optionen wählen. Nach ausdrücklicher Bestätigung werden nur Transkript/Sitzungsangaben übermittelt. Alle sieben Reportarten verwenden die bestehende Prompt- und Belegpipeline; Ergebnisse werden vor der Serverlöschung lokal gespeichert. Vergleich zweier Modelle läuft seriell, fertige Teilergebnisse bleiben bei Abbruch erhalten. Lokale Verarbeitung weiterhin im nativen Modus. Schlanke Windows-Laufzeit unterstützt jetzt auch Remote-Berichte; kein automatischer Fallback.

### Update und Neuinstallation unter Windows

Offizielle Altversionen mit unveränderter WinWhisper-Installationskennung werden erkannt. Das Setup zeigt die bisherige Version und den Installationsordner an; nach Bestätigung übernimmt die NSIS-Upgrade-Routine die Deinstallation der alten Programmdateien, auch bei einer Änderung des Programmordners. Aufnahmen, Projekte, Einstellungen, Modelle und die lokale Laufzeit im Benutzerordner bleiben erhalten. Vorher laufende Aufnahmen beenden. Ein fehlender Alt-Uninstaller oder zwei parallele Benutzer-/Computerregistrierungen erfordern zunächst eine Reparatur bzw. manuelle Entfernung der nicht benötigten Installation. Downgrades und unbeabsichtigte Wechsel zwischen Benutzer- und Computerinstallation werden blockiert. Unregistrierte portable Kopien und Installationen anderer Benutzer werden bewusst nicht automatisch gelöscht. Automatisierte Windows-CI testet die veröffentlichte Version 1.0.4 gegen das neue Setup mit Prüfsumme, Pfadwechsel und unveränderten Benutzerdaten.
