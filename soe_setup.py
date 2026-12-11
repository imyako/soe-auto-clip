from __future__ import annotations

"""Prepare the isolated SOE Python environment on Windows."""

import hashlib
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_DIR = ROOT / ".venv"
REQUIREMENTS = ROOT / "requirements.txt"
MARKER = ROOT / ".soe_requirements_sha256"


def run(command: list[str]) -> None:
    print("\n> " + " ".join(f'"{part}"' if " " in part else part for part in command))
    subprocess.run(command, check=True)


def main() -> int:
    if sys.version_info < (3, 11):
        print("SOE requires Python 3.11 or newer. Install Python 3.11+ and run START_SOE.bat again.")
        return 2
    if not REQUIREMENTS.is_file():
        print(f"Missing dependency file: {REQUIREMENTS}")
        return 2

    python = VENV_DIR / "Scripts" / "python.exe" if sys.platform == "win32" else VENV_DIR / "bin" / "python"
    if not python.is_file():
        print("Creating SOE's isolated Python environment...")
        venv.EnvBuilder(with_pip=True, clear=False).create(VENV_DIR)

    for folder in ("music", "upload_queue", "review_data", "downloads", "clips", "inbox"):
        (ROOT / folder).mkdir(parents=True, exist_ok=True)

    digest = hashlib.sha256(
        REQUIREMENTS.read_bytes() + f"|python={sys.version_info.major}.{sys.version_info.minor}".encode()
    ).hexdigest()
    installed = MARKER.read_text(encoding="utf-8").strip() if MARKER.exists() else ""

    if installed != digest:
        print("Installing or updating SOE dependencies. This only repeats when requirements change.")
        run([str(python), "-m", "pip", "install", "--upgrade", "pip"])
        run([str(python), "-m", "pip", "install", "-r", str(REQUIREMENTS)])
        MARKER.write_text(digest, encoding="utf-8")
    else:
        print("SOE Python dependencies are already up to date.")

    missing = [tool for tool in ("ffmpeg", "ffprobe") if not _available(tool)]
    if missing:
        print("\nWARNING: Missing external video tools: " + ", ".join(missing))
        print("Install FFmpeg and add its bin folder to PATH, then restart SOE.")
        print("SOE can open, but video rendering will not work until these tools are installed.")
    else:
        print("FFmpeg and FFprobe detected.")

    print("\nSOE setup complete.")
    return 0


def _available(command: str) -> bool:
    from shutil import which
    return which(command) is not None


if __name__ == "__main__":
    raise SystemExit(main())
