"""Lightweight Windows stdio entry; no WhisperX, Ollama or CUDA imports."""
import os
from pathlib import Path
import shutil

import imageio_ffmpeg


def main():
    directory = Path(os.environ["WINWHISPER_DATA"]) / "runtime" / "thin" / "bin"
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "ffmpeg.exe"
    source = Path(imageio_ffmpeg.get_ffmpeg_exe())
    if not target.is_file() or source.stat().st_size != target.stat().st_size:
        temp = target.with_suffix(".tmp")
        shutil.copy2(source, temp)
        os.replace(temp, target)
    os.environ["PATH"] = str(directory) + os.pathsep + os.environ.get("PATH", "")
    from whisperx_studio.thin_service import ThinService, serve
    serve(ThinService())


if __name__ == "__main__":
    main()
