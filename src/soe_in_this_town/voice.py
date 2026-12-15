"""Local narration: Kokoro when its model is downloaded, else the computer's own voice."""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import wave
from pathlib import Path
from typing import Any, Callable

from soe_paths import TOOLS_ROOT

KOKORO_DIR = TOOLS_ROOT / "kokoro"
KOKORO_RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
# Pinned so a changed or tampered download is rejected.
KOKORO_FILES = {
    "kokoro-v1.0.onnx": ("7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5", 325532387),
    "voices-v1.0.bin": ("bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d", 28214398),
}
ALLOWED_HOSTS = {"github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"}
VOICES = {
    "am_michael": "Michael (US, calm)",
    "am_fenrir": "Fenrir (US, deep)",
    "am_puck": "Puck (US, lively)",
    "bm_george": "George (UK)",
    "af_heart": "Heart (US, warm)",
    "af_bella": "Bella (US, bright)",
}
DEFAULT_VOICE = "am_michael"
RATE = 24000
_KOKORO: Any = None


def kokoro_ready() -> bool:
    try:
        import kokoro_onnx  # noqa: F401
    except Exception:
        return False
    return all((KOKORO_DIR / name).is_file() and (KOKORO_DIR / name).stat().st_size == size
               for name, (_, size) in KOKORO_FILES.items())


def voice_status() -> dict[str, Any]:
    ready = kokoro_ready()
    return {"engine": "kokoro" if ready else system_engine(), "kokoro_ready": ready,
            "voices": VOICES if ready else {}, "download_mb": round(sum(s for _, s in KOKORO_FILES.values()) / 1e6)}


def system_engine() -> str:
    if os.name == "nt":
        return "windows"
    if sys.platform == "darwin":
        return "mac"
    return "espeak" if (shutil.which("espeak-ng") or shutil.which("espeak")) else "none"


def download_kokoro(progress: Callable[[int], None]) -> None:
    """Fetch the pinned Kokoro model files from their official release."""
    KOKORO_DIR.mkdir(parents=True, exist_ok=True)
    total = sum(size for _, size in KOKORO_FILES.values())
    done = 0
    for name, (digest, size) in KOKORO_FILES.items():
        target = KOKORO_DIR / name
        if target.is_file() and target.stat().st_size == size:
            done += size
            continue
        part = target.with_name(name + ".part")
        hasher = hashlib.sha256()
        request = urllib.request.Request(KOKORO_RELEASE + name, headers={"User-Agent": "SOE"})
        with urllib.request.urlopen(request, timeout=60) as response:
            if (urllib.parse.urlsplit(response.geturl()).hostname or "") not in ALLOWED_HOSTS:
                raise RuntimeError("The voice download was redirected somewhere unexpected, so SOE stopped.")
            with part.open("wb") as handle:
                while chunk := response.read(1024 * 512):
                    handle.write(chunk)
                    hasher.update(chunk)
                    done += len(chunk)
                    progress(min(99, done * 100 // total))
        if hasher.hexdigest() != digest:
            part.unlink(missing_ok=True)
            raise RuntimeError("The voice model didn't match its expected checksum, so SOE deleted it.")
        part.replace(target)
    progress(100)


def _write_wav(path: Path, samples: Any, rate: int) -> None:
    import numpy as np
    pcm = (np.clip(np.asarray(samples, dtype="float32"), -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())


def _to_standard_wav(source: Path, target: Path) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(source), "-ac", "1",
                    "-ar", str(RATE), "-sample_fmt", "s16", str(target)], check=True, timeout=120)


def synthesize(text: str, target: Path, voice: str = DEFAULT_VOICE) -> str:
    """Speak text into a 24 kHz mono WAV. Returns the engine that spoke it."""
    global _KOKORO
    if kokoro_ready():
        from kokoro_onnx import Kokoro
        if _KOKORO is None:
            _KOKORO = Kokoro(str(KOKORO_DIR / "kokoro-v1.0.onnx"), str(KOKORO_DIR / "voices-v1.0.bin"))
        samples, rate = _KOKORO.create(text, voice=voice if voice in VOICES else DEFAULT_VOICE,
                                       speed=1.0, lang="en-gb" if voice.startswith("b") else "en-us")
        _write_wav(target, samples, rate)
        if rate != RATE:
            raw = target.with_suffix(".raw.wav")
            target.replace(raw)
            _to_standard_wav(raw, target)
            raw.unlink(missing_ok=True)
        return "kokoro"
    engine = system_engine()
    with tempfile.TemporaryDirectory() as tmp:
        spoken = Path(tmp) / "spoken.wav"
        if engine == "windows":
            # Text and path go in through the environment, never into the command itself.
            script = ("Add-Type -AssemblyName System.Speech;"
                      "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
                      "$s.SetOutputToWaveFile($env:SOE_TTS_OUT);$s.Speak($env:SOE_TTS_TEXT);$s.Dispose()")
            env = {**os.environ, "SOE_TTS_OUT": str(spoken), "SOE_TTS_TEXT": text}
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                           check=True, timeout=120, env=env,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        elif engine == "mac":
            text_file = Path(tmp) / "line.txt"
            text_file.write_text(text, encoding="utf-8")
            subprocess.run(["say", "-o", str(spoken), "--data-format=LEI16@24000", "-f", str(text_file)],
                           check=True, timeout=120)
        elif engine == "espeak":
            subprocess.run([shutil.which("espeak-ng") or "espeak", "-w", str(spoken), "--", text],
                           check=True, timeout=120)
        else:
            raise RuntimeError("No voice is available on this computer. Download the Kokoro voice in SOE.")
        _to_standard_wav(spoken, target)
    return engine


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as handle:
        return handle.getnframes() / float(handle.getframerate())


def join_lines(parts: list[Path], target: Path, gap: float = 0.3) -> list[float]:
    """Join beat WAVs with a short pause after each. Returns each beat's length including its pause."""
    silence = b"\x00\x00" * int(RATE * gap)
    lengths = []
    with wave.open(str(target), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        for part in parts:
            with wave.open(str(part), "rb") as handle:
                frames = handle.readframes(handle.getnframes())
                lengths.append(handle.getnframes() / float(RATE) + gap)
            out.writeframes(frames + silence)
    return lengths
