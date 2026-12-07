"""Speech to text for a video URL: yt-dlp downloads the audio, ffmpeg makes it 16 kHz mono,
whisper.cpp transcribes on this machine (no cost, nothing leaves the computer).

Measured 07/12/2026: an Instagram Reel downloaded with yt-dlp without login and transcribed
whole with ggml-large-v3-turbo. Instagram has no extractable subtitles (they are burned into the
video), so speech recognition is the only way to get what is said in a Reel.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .common import HOME, log

MODEL_DIRS = [HOME / "models", Path.home() / ".cache" / "whisper.cpp", Path.home() / ".cache" / "whisper"]
MODEL_PREFERENCE = [
    "ggml-large-v3-turbo.bin",
    "ggml-large-v3-turbo-q5_0.bin",
    "ggml-medium.bin",
    "ggml-small.bin",
    "ggml-base.bin",
]


def whisper_bin() -> str | None:
    return shutil.which("whisper-cli") or shutil.which("whisper-cpp")


def model_path() -> Path | None:
    env = os.environ.get("SOCIAL_LISTEN_WHISPER_MODEL")
    if env and Path(env).exists():
        return Path(env)
    for name in MODEL_PREFERENCE:
        for d in MODEL_DIRS:
            if (d / name).exists():
                return d / name
    return None


def available() -> bool:
    return bool(whisper_bin() and model_path() and shutil.which("ffmpeg"))


def transcribe_url(url: str, language: str = "auto") -> str:
    """Return the spoken text of a video URL, or '' when it cannot be done."""
    if not available():
        return ""
    try:
        return _transcribe(url, language)
    except subprocess.TimeoutExpired:
        log(f"  transcription timed out for {url}")
        return ""


def _transcribe(url: str, language: str) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        audio = Path(tmp) / "a"
        dl = subprocess.run(
            [sys.executable, "-m", "yt_dlp", "-q", "--no-warnings", "-f", "ba/b", "-o", str(audio) + ".%(ext)s", "--", url],
            capture_output=True,
            text=True,
            timeout=300,
        )
        files = list(Path(tmp).glob("a.*"))
        if dl.returncode != 0 or not files:
            log(f"  yt-dlp could not download {url}: {dl.stderr.strip()[-160:]}")
            return ""
        wav = Path(tmp) / "a.wav"
        subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-y", "-i", str(files[0]), "-ar", "16000", "-ac", "1", str(wav)],
            check=False,
            timeout=300,
        )
        if not wav.exists():
            return ""
        out = subprocess.run(
            [whisper_bin(), "-m", str(model_path()), "-f", str(wav), "-l", language, "-nt", "-np"],
            capture_output=True,
            text=True,
            timeout=1800,
        )
        return " ".join(out.stdout.split())
