# ADR-001 – getrennte Serverbasis (vorgeschlagen / teilweise umgesetzt)

Bezug #10, #11, #12, #24. Electron nutzt desktop/main.cjs, runtime.cjs und
backend.cjs. desktop_service.py verwaltet lokale Projekte, AudioEdit, Jobs und
Reports; windows_service.py startet WhisperX. analysis.py und reports.py
koppeln LLM-Aufrufe an Ollama. core.py definiert Projektformat v1,
Segmentnormalisierung, Schnittspannen und Fingerprints.

Erstes Inkrement: separates server/-Verzeichnis, Docker Compose, Gateway und
Modellservice getrennt; lokales Desktop-Verhalten bleibt unverändert.
Standardbibliothek-Gateway ausschließlich für Discovery auf Loopback, vor
Inferenzbetrieb produktiven ASGI-Server mit Limits und OpenAPI festlegen.
Ollama-Image entspricht bestehendem Container-Pin, CPU/NVIDIA exklusiv.
ASR-Worker und persistente Queue folgen. Kein stiller Remote-/Cloud-Fallback.

Zielverträge: ASR und LLM unabhängig, Modell-IDs, API-Version, Jobstatus,
Abbruch und Resultat, keine lokalen Pfade oder Shellbefehle übertragen.
Zeitbasis Sekunden der gerenderten Fassung, Projektfingerprint für Konflikte,
stabile Segment-IDs und Quellbezüge; Projektverwaltung/Export lokal.
Thin-Core (gebündelt ohne ML vs Node-Port), Queue, Upload, Scopes und
Datenhaltung bleiben in #11–18 zu entscheiden. Keine produktive Inferenz
vor TLS, Auftragsautorisierung, Ressourcenlimits und Löschkonzept.
