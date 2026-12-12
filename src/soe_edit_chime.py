"""Local, best-effort notification for new decode-verified SOE exports."""
from __future__ import annotations

import contextvars
import io
import json
import math
import os
import struct
import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path

_registered: contextvars.ContextVar[set[str] | None] = contextvars.ContextVar("edit_ready_exports", default=None)
_play_lock = threading.Lock()
_pending = False


def begin_registration():
    return _registered.set(set())


def end_registration(token) -> bool:
    ready = bool(_registered.get())
    _registered.reset(token)
    return ready


def _manifest_rows(manifest: Path) -> list[dict]:
    try:
        rows = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _manifest_path(manifest: Path, name: str) -> Path:
    output = Path(name)
    return (output if output.is_absolute() else manifest.parent / output).resolve()


def existing_edits(manifest: Path) -> tuple[set[str], set[Path]]:
    ids: set[str] = set()
    paths: set[Path] = set()
    if _registered.get() is not None:
        try:
            # Old orphaned files are not new merely because this run registers them.
            paths.update(file.resolve() for file in manifest.parent.glob("SOE_clip_*.mp4"))
        except (OSError, ValueError, RuntimeError):
            pass
        for row in _manifest_rows(manifest):
            if isinstance(row.get("clip_id"), str):
                ids.add(row["clip_id"])
            if isinstance(row.get("file"), str):
                try:
                    paths.add(_manifest_path(manifest, row["file"]))
                except (OSError, ValueError, RuntimeError):
                    continue
    return ids, paths


def record_committed_exports(manifest: Path, previous: tuple[set[str], set[Path]]) -> None:
    registered = _registered.get()
    if registered is None:
        return
    ids, paths = previous
    for row in _manifest_rows(manifest):
        ident = row.get("clip_id")
        name = row.get("file")
        qa = row.get("technical_qa")
        if (not isinstance(ident, str) or not ident or ident in ids
                or not isinstance(name, str) or not isinstance(qa, dict) or qa.get("status") != "passed"):
            continue
        media = qa.get("output")
        if (not isinstance(media, dict) or media.get("full_decode_integrity") != "passed"
                or type(media.get("size_bytes")) is not int or media["size_bytes"] <= 0):
            continue
        try:
            output = _manifest_path(manifest, name)
            if (output not in paths and output.parent == manifest.parent.resolve() and output.is_file()
                    and output.stat().st_size == media["size_bytes"]):
                registered.add(ident)
        except (OSError, ValueError, RuntimeError):
            continue


def enabled(preferences: Path) -> bool:
    try:
        settings = json.loads(preferences.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return True
    except (OSError, ValueError):
        # An unreadable saved preference must not silently unmute a user.
        return False
    return isinstance(settings, dict) and settings.get("edit_ready_chime") is True


def save_enabled(preferences: Path, value: bool) -> None:
    preferences.parent.mkdir(parents=True, exist_ok=True)
    path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=preferences.parent, delete=False) as file:
            path = Path(file.name)
            json.dump({"edit_ready_chime": value}, file)
        os.replace(path, preferences)
    finally:
        if path is not None:
            path.unlink(missing_ok=True)


def chime_wav() -> bytes:
    """A quiet two-note chime, generated without any bundled or fetched audio."""
    rate = 24_000
    frames = bytearray()
    for i in range(round(rate * 0.32)):
        t = i / rate
        signal = 0.0
        for start, hz in ((0.0, 660), (0.105, 880)):
            n = t - start
            if 0 <= n < 0.20:
                envelope = min(1.0, n / 0.014) * (1 - n / 0.20) ** 2
                signal += 0.12 * envelope * math.sin(2 * math.pi * hz * n)
        frames.extend(struct.pack("<h", round(32_767 * signal)))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(frames)
    return buffer.getvalue()


def _play_native(payload: bytes) -> None:
    if sys.platform == "win32":
        import winsound

        # In-memory WAV playback is synchronous; this always runs off the worker.
        winsound.PlaySound(payload, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
    elif sys.platform == "darwin" and Path("/usr/bin/afplay").is_file():
        with tempfile.TemporaryDirectory(prefix="soe-edit-ready-") as folder:
            audio = Path(folder) / "ready.wav"
            audio.write_bytes(payload)
            subprocess.run(["/usr/bin/afplay", str(audio)], timeout=3,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def notify_edit_ready(preferences: Path, shutdown: threading.Event) -> None:
    """Coalesce near-simultaneous scan and live commits; never block either worker."""
    global _pending
    if sys.platform not in {"win32", "darwin"} or shutdown.is_set():
        return

    def play_if_enabled() -> None:
        global _pending
        try:
            if not shutdown.is_set() and enabled(preferences):
                _play_native(chime_wav())
        except (OSError, RuntimeError, ImportError, subprocess.SubprocessError):
            pass
        finally:
            with _play_lock:
                _pending = False

    with _play_lock:
        if _pending:
            return
        _pending = True
        try:
            worker = threading.Timer(0.45, play_if_enabled)
            worker.daemon = True
            worker.start()
        except (OSError, RuntimeError):
            _pending = False
