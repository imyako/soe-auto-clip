"""Windows Start menu launcher. Updates require confirmation in Settings."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def log(root: Path, message: str) -> None:
    try:
        folder = root / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "bootstrap.log").open("a", encoding="utf-8") as handle:
            handle.write(message.rstrip() + "\n")
    except OSError:
        pass


def main() -> int:
    install_root = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    app = install_root / "SOE.exe"
    data_root = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "YaKo" / "SOE"
    if not app.is_file():
        log(data_root, "SOE.exe is missing. Reinstall with SOE-Setup.exe.")
        return 1
    try:
        subprocess.Popen([str(app)], cwd=str(install_root), close_fds=True)
        return 0
    except OSError as exc:
        log(data_root, f"SOE launch failed: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
