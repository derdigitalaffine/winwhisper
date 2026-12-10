"""Bounded PCM upload and local WhisperX subprocess adapter (development only)."""
import hashlib
import importlib.util
import math
import os
import re
import signal
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import json
from pathlib import Path
from .jobs import JobError

MODELS = ("tiny", "base", "small", "medium", "large-v3")
LANGUAGES = ("auto", "de", "en")
MAX_AUDIO = 44 + 3 * 3600 * 32000 + 15 * 60 * 32000
MAX_COMPRESSED_AUDIO = 64 * 1024**2
AUDIO_DURATION_LIMIT = 3 * 3600 + 15 * 60
AUDIO_QUOTA = 2 * 1024**3
MAX_RESULT = 8 * 1024**2
UPLOAD_TIMEOUT = 600
UPLOAD_LOCK = threading.Lock()
CLI = Path("/opt/engine/whisperx_cli.py")


def validate_header(header, length):
    if len(header) != 44:
        raise JobError(400, "invalid_wav")
    # Canonical 44-byte PCM RIFF header; reject unknown chunks and compressed audio.
    riff, size, wave, fmt, fmtlen, encoding, channels, rate, byte_rate, align, bits, data, count = struct.unpack(
        "<4sI4s4sIHHIIHH4sI", header)
    if (riff, wave, fmt, fmtlen, encoding, channels, rate, byte_rate, align, bits, data) != (
            b"RIFF", b"WAVE", b"fmt ", 16, 1, 1, 16000, 32000, 2, 16, b"data"):
        raise JobError(400, "invalid_wav")
    if length <= 44 or size != length - 8 or count != length - 44 or count % 2:
        raise JobError(400, "invalid_wav_length")


def receive_audio(stream, length, expected, store, clock=time.monotonic, media_type="audio/wav"):
    limit = MAX_AUDIO if media_type == "audio/wav" else MAX_COMPRESSED_AUDIO
    if length > limit:
        raise JobError(413, "audio_too_large")
    minimum = 44 if media_type == "audio/wav" else 1
    if length <= minimum or not re.fullmatch(r"[a-f0-9]{64}", expected):
        raise JobError(400, "invalid_audio_metadata")
    # One upload at a time bounds disk pressure. No whole-file allocation.
    with UPLOAD_LOCK:
        used = sum(p.stat().st_size for p in store.audio_dir.iterdir() if p.is_file())
        if used + length > AUDIO_QUOTA:
            raise JobError(429, "audio_quota")
        disk = os.statvfs(store.audio_dir)
        if disk.f_bavail * disk.f_frsize < length + 128 * 1024**2:
            raise JobError(507, "insufficient_storage")
        name = None
        deadline = clock() + UPLOAD_TIMEOUT
        digest = hashlib.sha256()
        try:
            with tempfile.NamedTemporaryFile(dir=store.audio_dir, suffix=".upload", delete=False) as out:
                name = Path(out.name)
                if media_type == "audio/wav":
                    header = stream.read(44)
                    validate_header(header, length)
                    out.write(header)
                    digest.update(header)
                    remaining = length - 44
                else:
                    remaining = length
                while remaining:
                    if clock() >= deadline:
                        raise JobError(408, "upload_timeout")
                    # BufferedReader.read1 prevents trickle uploads from hiding the deadline.
                    read = getattr(stream, "read1", stream.read)
                    chunk = read(min(remaining, 256 * 1024))
                    if not chunk:
                        raise JobError(400, "incomplete_upload")
                    out.write(chunk)
                    digest.update(chunk)
                    remaining -= len(chunk)
                if digest.hexdigest() != expected:
                    raise JobError(400, "audio_checksum_mismatch")
                out.flush()
                os.fsync(out.fileno())
            return name
        except BaseException:
            if name is not None:
                name.unlink(missing_ok=True)
            raise


def decode_opus(source, store, run=subprocess.run):
    """Decode a bounded Ogg/Opus upload to the canonical WhisperX PCM format."""
    with UPLOAD_LOCK:
        return _decode_opus_locked(source, store, run)


def _decode_opus_locked(source, store, run):
    source = Path(source)
    directory = Path(tempfile.mkdtemp(prefix="asr-decode-", dir=store.audio_dir))
    raw_target = directory / "canonical.pcm"
    target = directory / "canonical.wav"
    common = ["-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe"]
    # ffprobe does not support ffmpeg's -nostdin option.
    probe = ["ffprobe", *common[1:], "-show_entries", "format=format_name,duration:stream=codec_name,codec_type",
             "-of", "json", str(source)]
    try:
        metadata = json.loads(run(probe, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True, timeout=30, check=True).stdout)
        streams = metadata.get("streams", [])
        if (metadata.get("format", {}).get("format_name") != "ogg" or len(streams) != 1
                or streams[0].get("codec_type") != "audio" or streams[0].get("codec_name") != "opus"):
            raise JobError(400, "invalid_opus_audio")
        duration = float(metadata["format"]["duration"])
        if not math.isfinite(duration) or duration <= 0 or duration > AUDIO_DURATION_LIMIT:
            raise JobError(413, "audio_duration_limit")
        expected_size = 44 + int(duration * 32000)
        used = sum(p.stat().st_size for p in store.audio_dir.iterdir() if p.is_file())
        if used + expected_size > AUDIO_QUOTA:
            raise JobError(429, "audio_quota")
        disk = os.statvfs(store.audio_dir)
        if disk.f_bavail * disk.f_frsize < expected_size + 128 * 1024**2:
            raise JobError(507, "insufficient_storage")
        command = ["ffmpeg", *common, "-i", str(source), "-map", "0:a:0", "-vn",
                   "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", "-fs", str(MAX_AUDIO - 44),
                   "-f", "s16le", str(raw_target)]
        run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=1800, check=True)
        pcm_size = raw_target.stat().st_size
        size = pcm_size + 44
        if size > MAX_AUDIO or pcm_size % 2:
            raise JobError(413, "audio_too_large")
        # Build our canonical 44-byte PCM WAV header. FFmpeg's WAV muxer may
        # add LIST/INFO chunks that the strict WAV validator intentionally rejects.
        header = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + pcm_size, b"WAVE",
                             b"fmt ", 16, 1, 1, 16000, 32000, 2, 16, b"data", pcm_size)
        with target.open("xb") as output, raw_target.open("rb") as pcm:
            output.write(header)
            shutil.copyfileobj(pcm, output, 1024 * 1024)
        raw_target.unlink()
        with target.open("rb") as audio:
            validate_header(audio.read(44), size)
        decoded_duration = pcm_size / 32000
        # Reject truncated output (including ffmpeg's -fs safety stop) and
        # mismatched container duration; never silently transcribe a prefix.
        if abs(decoded_duration - duration) > 1.0:
            raise JobError(400, "invalid_opus_duration")
        return target
    except JobError:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    except (OSError, ValueError, subprocess.SubprocessError):
        shutil.rmtree(directory, ignore_errors=True)
        raise JobError(400, "invalid_opus_audio") from None


def normalize(data, duration):
    if not isinstance(data, dict) or not isinstance(data.get("segments"), list):
        raise JobError(502, "invalid_asr_result")
    result = []
    for index, row in enumerate(data["segments"]):
        try:
            start, end = float(row["start"]), float(row["end"])
            text = row["text"]
            if not isinstance(text, str) or not math.isfinite(start) or not math.isfinite(end) or not 0 <= start <= end <= duration + 0.1:
                raise ValueError()
            text.encode("utf-8")
        except (KeyError, TypeError, ValueError, UnicodeError):
            raise JobError(502, "invalid_asr_result") from None
        speaker = row.get("speaker")
        if not isinstance(speaker, str) or not speaker or len(speaker) > 80:
            speaker = "UNBEKANNT"
        result.append({"id": f"s{index+1:05d}", "start": start, "end": end,
                       "text": text.strip(), "speaker": speaker})
    return result


class WhisperX:
    def __init__(self, profile, llm, cli=CLI):
        self.profile = profile
        self.llm = llm
        self.cli = cli
        self.inference_lock = threading.Lock()

    def models(self):
        if not self.cli.is_file():
            return []
        cache = Path(os.environ.get("HF_HOME", "/models/huggingface")) / "hub"
        result = []
        for model in MODELS:
            for path in (cache / ("models--Systran--faster-whisper-" + model) / "snapshots").glob("*"):
                if all((path / name).is_file() for name in ("config.json", "model.bin", "tokenizer.json")):
                    if (path / "model.bin").stat().st_size >= 1024**2:
                        result.append(model)
                        break
        return result

    def diarization_available(self):
        if importlib.util.find_spec("pyannote.audio") is None:
            return False
        cache = Path(os.environ.get("HF_HOME", "/models/huggingface")) / "hub"
        snapshots = cache / "models--pyannote--speaker-diarization-community-1" / "snapshots"
        for config in snapshots.glob("*/config.yaml"):
            root = config.parent
            if all((root / name).is_file() for name in (
                "embedding/pytorch_model.bin", "segmentation/pytorch_model.bin",
                "plda/plda.npz", "plda/xvec_transform.npz",
            )):
                return True
        return False

    def generate(self, job, payload, audio, cancelled):
        model = payload["model"]
        if model not in self.models():
            raise JobError(409, "asr_model_unavailable")
        if cancelled():
            raise JobError(409, "cancelled")
        diarize = payload.get("diarize", False)
        speaker_count = payload.get("speaker_count", "auto")
        if not isinstance(diarize, bool) or (speaker_count != "auto" and
                (not isinstance(speaker_count, int) or isinstance(speaker_count, bool) or not 1 <= speaker_count <= 15)):
            raise JobError(400, "invalid_asr_options")
        if diarize and not self.diarization_available():
            raise JobError(501, "diarization_unavailable")
        # No simultaneous queued LLM/ASR work. Unload cached Ollama models first
        # on NVIDIA to avoid needless VRAM pressure. Fail rather than racing an
        # unreachable LLM service whose GPU state is unknown.
        if self.profile == "nvidia":
            try:
                for item in self.llm.request("/api/ps").get("models", []):
                    self.llm.request("/api/generate", {"model": item["name"], "keep_alive": 0})
            except Exception:
                raise JobError(503, "gpu_release_failed") from None
        duration = (audio.stat().st_size - 44) / 32000
        with tempfile.TemporaryDirectory(prefix="asr-", dir=audio.parent) as output:
            cmd = [sys.executable, str(self.cli), str(audio), "--model", model,
                   "--studio-performance", "--device", "cuda" if self.profile == "nvidia" else "cpu",
                   "--vad_method", "silero", "--output_format", "json", "--output_dir", output]
            if payload["language"] != "auto":
                cmd.extend(["--language", payload["language"]])
            if diarize:
                cmd.extend(["--diarize", "--max_speakers", str(15 if speaker_count == "auto" else speaker_count)])
                if speaker_count != "auto":
                    cmd.extend(["--min_speakers", str(speaker_count)])
            env = dict(os.environ, HF_HUB_DISABLE_TELEMETRY="1", PYANNOTE_METRICS_ENABLED="0", DO_NOT_TRACK="1")
            # No payload-derived environment, token or URL. Model/align assets may
            # be downloaded from upstream by the inference libraries if missing.
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, env=env, start_new_session=True)
            deadline = time.monotonic() + 4 * 3600
            try:
                while proc.poll() is None:
                    if cancelled() or time.monotonic() >= deadline:
                        raise JobError(409, "asr_cancelled_or_timeout")
                    time.sleep(0.25)
                if proc.returncode:
                    raise JobError(502, "asr_failed")
            finally:
                # The CLI starts its own child; terminate the entire process group.
                if proc.poll() is None:
                    try:
                        os.killpg(proc.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        pass
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    proc.wait()
            result_path = Path(output) / (audio.stem + ".json")
            if not result_path.is_file() or result_path.stat().st_size > MAX_RESULT:
                raise JobError(502, "invalid_asr_result")
            data = json.loads(result_path.read_text(encoding="utf-8"))
            return {"type": "asr", "model": model, "duration": duration,
                    "language": data.get("language"), "segments": normalize(data, duration)}
