# WinWhisper Studio 1.0.5 – Serverbetrieb und Installationsverbesserungen

- Erkennt registrierte Altinstallationen vor dem Setup, zeigt die installierte Version und den bisherigen Ordner an und verwendet die reguläre datenerhaltende NSIS-Upgrade-Routine.
- Blockiert unbeabsichtigte Downgrades und das Überschreiben unvollständig registrierter Installationen. Projekte, Aufnahmen, Einstellungen und Modelle bleiben im Benutzerordner.
- Experimenteller zentraler Modellserver mit Docker Compose, optionalem WhisperX, Ollama, HTTPS, individuellen Tokens, Auftragswarteschlange und lokalem Administrationsportal.
- Windows-Serverprofile, optionale schlanke Projektlaufzeit, Remote-Batch-Transkription und sieben strukturierte Auswertungsarten. Keine automatische Übertragung; nur ausdrücklich bestätigte Testdaten.
- Entwicklungsvorschau: produktive Sicherheitsfreigabe, vollständige Neuinstallation auf realer Windows-Hardware und tatsächliche GPU-Inferenz bleiben zu prüfen. Lokaler Betrieb weiterhin möglich.
