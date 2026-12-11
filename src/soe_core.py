"""Python bridge to the optional native SOE Core executable."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from soe_paths import SOURCE_ROOT


def _engine_filename() -> str:
    return "soe-core.exe" if os.name == "nt" else "soe-core"


@lru_cache(maxsize=1)
def _engine_executable() -> Path | None:
    filename = _engine_filename()
    candidates: list[Path] = []
    override = os.environ.get("SOE_CORE_EXE")
    if override:
        candidates.append(Path(override).expanduser())

    bundled_root = getattr(sys, "_MEIPASS", None)
    if bundled_root:
        candidates.append(Path(bundled_root) / filename)
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / filename)
    candidates.append(SOURCE_ROOT / "rust" / "soe-core" / "target" / "release" / filename)

    on_path = shutil.which(filename)
    if on_path:
        candidates.append(Path(on_path))
    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate.resolve()
        except OSError:
            continue
    return None


def engine_status() -> dict[str, str | None]:
    executable = _engine_executable()
    if executable is None:
        return {"name": "SOE Core", "backend": "Python fallback", "version": None}
    try:
        result = subprocess.run(
            [str(executable), "--version"], check=True, capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
        details = json.loads(result.stdout)
        return {
            "name": str(details.get("engine") or "SOE Core"),
            "backend": "Rust",
            "version": str(details.get("version") or "unknown"),
        }
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError, TypeError, ValueError):
        return {"name": "SOE Core", "backend": "Python fallback", "version": None}


def _python_scan(directory: Path, extensions: set[str]) -> list[Path]:
    if not directory.is_dir():
        return []
    files: list[tuple[float, str, Path]] = []
    try:
        for item in directory.iterdir():
            try:
                if item.is_file() and item.suffix.lower() in extensions:
                    stat = item.stat()
                    files.append((stat.st_mtime, str(item).casefold(), item))
            except OSError:
                continue
    except OSError:
        return []
    files.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in files]


def scan_media_files(directory: str | Path, extensions: Iterable[str]) -> list[Path]:
    """Return matching top-level files, oldest first, using Rust when available."""
    root = Path(directory).expanduser()
    normalized = {
        str(extension).lower()
        if str(extension).startswith(".")
        else "." + str(extension).lower()
        for extension in extensions
        if str(extension).strip(".")
    }
    if not normalized or not root.is_dir():
        return []

    executable = _engine_executable()
    if executable is not None:
        command = [
            str(executable), "scan-files", str(root),
            *sorted(extension.lstrip(".") for extension in normalized),
        ]
        try:
            result = subprocess.run(
                command, check=True, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=20,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
            )
            rows = json.loads(result.stdout)
            if not isinstance(rows, list):
                raise ValueError("SOE Core returned an invalid scan result.")
            output: list[Path] = []
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row.get("path"), str):
                    raise ValueError("SOE Core returned an invalid media path.")
                output.append(Path(row["path"]))
            return output
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError, TypeError, ValueError):
            pass
    return _python_scan(root, normalized)



def probe_media(path: str | Path) -> dict[str, Any]:
    """Read media streams through Rust SOE Core, with a direct ffprobe fallback."""
    media_path = Path(path).expanduser()
    if not media_path.is_file():
        raise FileNotFoundError(f"Media file not found: {media_path}")

    executable = _engine_executable()
    if executable is not None:
        try:
            result = subprocess.run(
                [str(executable), "probe-media", str(media_path)],
                check=True, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=30,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
            )
            details = json.loads(result.stdout)
            if isinstance(details, dict) and isinstance(details.get("streams"), list):
                return details
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError, TypeError, ValueError):
            pass

    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error", "-show_entries",
                "format=duration:stream=codec_type,codec_name,width,height,sample_rate,channels",
                "-of", "json", str(media_path),
            ],
            check=True, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
        details = json.loads(result.stdout)
        if not isinstance(details, dict) or not isinstance(details.get("streams"), list):
            raise ValueError("FFprobe returned an invalid media description.")
        return details
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError, TypeError, ValueError) as exc:
        raise RuntimeError(f"Could not validate rendered media: {exc}") from exc


def engine_backend() -> str:
    return str(engine_status()["backend"])
