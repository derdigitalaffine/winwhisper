# WinWhisper Studio v1.0.4 — einfachere Einrichtung und mehr Stabilität

## Windows-Schnellstart

- Geführte Ersteinrichtung: Python, WhisperX und das ausgewählte Sprachmodell werden über einen gemeinsamen Einstieg eingerichtet.
- Automatische NVIDIA-Erkennung mit CPU-Fallback; Docker und WSL bleiben optional.
- Klare Installationsschritte, sichtbare Fehler, erneuter Versuch und Abbruch laufender Modell-Downloads.
- Bereits geprüfte Laufzeiten und vorhandene Modelle werden wiederverwendet.
- Erweiterte Einrichtung, Reparatur, GPU-Diagnose und optionale Ollama-Modelle bleiben verfügbar.
- Längere Installations-Timeouts, pip-Wiederholungen und Schutz vor paralleler Einrichtung bzw. versehentlichem Schließen.

## Stabilität

- Audiowiedergabe mit Sonderzeichen in Dateipfaden korrigiert.
- WAV-Reparatur nach unterbrochenen Aufnahmen: inkonsistente Längenfelder und unvollständige letzte Samples werden korrigiert.
- Präzise Zeitformatierung und robustere Validierung der Zeiteingabe.
- Zusätzliche Regressionstests für Einrichtung, Audio und Zeitleiste.

## Installation

Die Windows-x64-Setup-EXE installieren und WinWhisper starten. Bei Bedarf im Einrichtungsdialog das Sprachmodell auswählen (Standard: Small) und „Automatisch einrichten“ wählen. Für die Ersteinrichtung werden Internet und mehrere GB freier Speicher benötigt. Der Installer ist nicht digital signiert; vorhandene Projekte, Aufnahmen und Modelle bleiben bei einem Update erhalten.

Die Veröffentlichung erfolgt nach erfolgreichem Windows-Build, nativem CPU-Smoke-Test, CUDA-DLL-Test und SHA-256-Prüfung. Ein echter NVIDIA-Hardwaretest ist durch die CI nicht abgedeckt.
