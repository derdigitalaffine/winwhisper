"""Local project service without ML libraries or local inference."""
from .windows_service import WindowsService, serve


class ThinService(WindowsService):
    def __init__(self, emit=None):
        super().__init__(emit)
        self.settings["live"] = False
        self.settings["diarize"] = False
        self.models = []
        self.model_status = "Serverbetrieb · keine lokale KI"

    def _refresh_connections(self):
        self.models = []
        self.model_status = "Serverbetrieb · keine lokale KI"
        self.push()

    def validate_settings(self, values, available_microphone=True):
        if values.get("live") or values.get("diarize"):
            raise ValueError("Live-ASR und Sprechertrennung sind im schlanken Serverbetrieb noch nicht verfügbar.")
        super().validate_settings(values, available_microphone)

    def command(self, action, data):
        if action in ("transcribe", "generate", "setup_speakers", "model_pull", "warmup_asr", "remove_asr"):
            raise ValueError("Keine lokale KI im Serverbetrieb. Bitte Remote-Transkription im Serverprofil starten. Lokale Auswertungen erfordern den nativen Modus.")
        return super().command(action, data)
