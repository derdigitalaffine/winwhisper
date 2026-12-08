# WinWhisper Studio 1.0.9 – Remote-ASR-Modellauswahl korrigiert

- Behebt einen Fehler, bei dem der Windows-Dienst die freigegebenen Servermodelle über ein nicht vorhandenes Klassenattribut abfragte und dadurch Remote-ASR vor dem Upload abbrach.

# WinWhisper Studio 1.0.8 – Serveraufnahme mit Fortschrittsanzeige

- Servermodus transkribiert Mikrofonaufnahmen jetzt nach dem Stoppen: Die Datei bleibt bis zur ausdrücklichen Bestätigung lokal, wird danach an das ausgewählte Whisper-Modell gesendet und lokal ins Projekt übernommen.
- Die Oberfläche zeigt Serverprüfung, Erreichbarkeit, lokale Aufnahme, Upload und laufende Verarbeitung mit Statusmeldungen an. Serverseitige Live-Textvorschau wird als nicht verfügbar gekennzeichnet.
- Lokale Transkription und lokale Live-Vorschau bleiben im lokalen Modus erhalten.

# WinWhisper Studio 1.0.7 – Serverauswahl in Windows-Einstellungen

- Zeigt den Schalter „Lokal / WinWhisper-Server“ zuverlässig in den Transkriptionseinstellungen auf Windows, auch wenn der interne Laufzeitstatus anders benannt ist.
- Die Windows-Serverprofile stehen damit auch in der Modellauswahl für Auswertungen bereit.

# WinWhisper Studio 1.0.6 – Servertranskription auswählen

- Windows-Transkription kann in den Einstellungen zwischen lokal und WinWhisper-Server umgeschaltet werden. Serverprofil und freigegebenes Whisper-Modell werden geprüft; die Übertragung braucht weiterhin eine ausdrückliche Bestätigung.
- Whisper medium ist auf dem WinWhisper-Server zusätzlich zu small verfügbar.

# WinWhisper Studio 1.0.5 – Serverbetrieb und Installationsverbesserungen

- Erkennt registrierte Altinstallationen vor dem Setup, zeigt die installierte Version und den bisherigen Ordner an und verwendet die reguläre datenerhaltende NSIS-Upgrade-Routine.
- Blockiert unbeabsichtigte Downgrades und das Überschreiben unvollständig registrierter Installationen. Projekte, Aufnahmen, Einstellungen und Modelle bleiben im Benutzerordner.
- Experimenteller zentraler Modellserver mit Docker Compose, optionalem WhisperX, Ollama, HTTPS, individuellen Tokens, Auftragswarteschlange und lokalem Administrationsportal.
- Windows-Serverprofile, optionale schlanke Projektlaufzeit, Remote-Batch-Transkription und sieben strukturierte Auswertungsarten. Keine automatische Übertragung; nur ausdrücklich bestätigte Testdaten.
- Entwicklungsvorschau: produktive Sicherheitsfreigabe, vollständige Neuinstallation auf realer Windows-Hardware und tatsächliche GPU-Inferenz bleiben zu prüfen. Lokaler Betrieb weiterhin möglich.
