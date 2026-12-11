# WinWhisper Studio 1.2.2 – lokale CUDA-Transkription

- Verhindert den Startabbruch durch einen für WhisperX ungültigen Rechenmodus. Bei nutzbarem CUDA und bestätigter Unterstützung verwendet die lokale Transkription vorzugsweise `float16`.
- Bei knappem GPU-Speicher erfolgt ein erneuter Versuch mit Batch 1 und, falls unterstützt, `int8`. Nur im Automatikmodus ist ein sichtbarer CPU-Fallback möglich.
- Serverprofile und direkte Live-Transkription bleiben unverändert.

# WinWhisper Studio 1.2.1 – Oberfläche angeglichen

- Übernimmt die Gestaltung der installierten WhisperX-Studio-Version für Farben, Bereiche, Dialoge und Bedienelemente.
- Windows-Einrichtung, Serverprofile und Hardwaredetails behalten ihre Funktionen und verwenden passende Oberflächenfarben.

# WinWhisper Studio 1.2.0 – Server-Sprechertrennung

- Servertranskription kann die Sprechertrennung des Servers nutzen; verfügbare Funktion wird beim Servertest erkannt.
- Sprecherzahl und aktivierte Sprechertrennung werden von Windows und Linux über die komprimierte Audioübertragung an den Server übergeben.
- Live-Aufnahmen zeigen weiter Soforttext; bei aktivierter Sprechertrennung erstellt der Server nach Aufnahmeende das finale Transkript mit Sprecherzuordnung.
- Die Windows-Einstellung „Lokal / Server“ und Sprechertrennungsoptionen bleiben nutzbar und blockieren den Auftrag nur, wenn der Server die Funktion nicht anbietet.
- Behebt außerdem die Übernahme des fertigen Live-Servertranskripts ins lokale Projekt nach Ende der Aufnahme.

- Behebt die Übernahme des fertigen Live-Servertranskripts ins lokale Projekt nach Ende der Aufnahme.

# WinWhisper Studio 1.1.0 – Live-Servertranskription

- Mikrofonaufnahmen können während der Aufnahme live an den WinWhisper-Server übertragen und dort fortlaufend transkribiert werden.
- Audio wird clientseitig in kurze Opus-Chunks mit 16 kHz und 24 kbit/s komprimiert übertragen; Servertext erscheint laufend als Vorschau und wird beim Stoppen ins lokale Projekt übernommen.
- Serververarbeitung zeigt Sitzungsstatus und Fehler an; die vorhandene lokale Aufnahme bleibt als Rückfallebene erhalten.
- Live-Sitzungen sind an den API-Nutzer gebunden, werden nach Inaktivität beendet und teilen die einzelne ASR-Inferenz mit anderen Serveraufträgen.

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
