"""Read-only, bounded device and local Ollama metadata for SOE's setup view."""
from __future__ import annotations

import csv
import ctypes
from datetime import datetime, timezone
import http.client
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time

MIB = 1024 * 1024
CACHE_SECONDS = 15
_CACHE_LOCK = threading.Lock()
_BUSY = threading.Lock()
_CACHE = None
_LAST_WHISPER_FALLBACK: str | None = None


def note_whisper_cuda_load_failure() -> None:
    """Called by the parent only after a validated owned transcription result."""
    global _LAST_WHISPER_FALLBACK
    with _CACHE_LOCK:
        _LAST_WHISPER_FALLBACK = datetime.now(timezone.utc).isoformat()


def _run_readonly(args: list[str]) -> str:
    try:
        result = subprocess.run(
            args, stdin=subprocess.DEVNULL, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=1.5, check=True,
            **({"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}),
        )
        return result.stdout[:16_384]
    except (OSError, subprocess.SubprocessError):
        return ""


def _ram() -> dict:
    total = available = None
    try:
        if sys.platform == "win32":
            class MemoryStatus(ctypes.Structure):
                _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
                    (name, ctypes.c_uint64) for name in (
                        "total_physical", "available_physical", "total_page", "available_page",
                        "total_virtual", "available_virtual", "extended_virtual",
                    )
                ]

            status = MemoryStatus()
            status.length = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                total, available = status.total_physical, status.available_physical
        elif sys.platform == "darwin":
            total = int(_run_readonly(["/usr/sbin/sysctl", "-n", "hw.memsize"]))
        elif sys.platform.startswith("linux"):
            with Path("/proc/meminfo").open(encoding="ascii") as source:
                values = {row.split(":", 1)[0]: row.split()[1] for row in source if row.startswith(("MemTotal:", "MemAvailable:"))}
            total = int(values["MemTotal"]) * 1024
            available = int(values["MemAvailable"]) * 1024
    except (OSError, KeyError, ValueError, IndexError, AttributeError):
        pass
    return {"total_bytes": total, "available_bytes": available}


def _nvidia_smi_paths() -> tuple[Path, ...]:
    if sys.platform == "win32":
        windows = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        programs = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        return (windows / "System32" / "nvidia-smi.exe",
                programs / "NVIDIA Corporation" / "NVSMI" / "nvidia-smi.exe")
    if sys.platform.startswith("linux"):
        return (Path("/usr/bin/nvidia-smi"),)
    return ()


def _nvidia() -> dict:
    candidates = _nvidia_smi_paths()
    command = next((path for path in candidates if path.is_absolute() and path.is_file()), None)
    devices = []
    if command is not None:
        output = _run_readonly([str(command), "--query-gpu=name,memory.free,memory.total",
                                "--format=csv,noheader,nounits"])
        for row in csv.reader(io.StringIO(output)):
            if len(row) != 3:
                continue
            try:
                name, free, total = row[0].strip(), int(row[1]), int(row[2])
            except ValueError:
                continue
            if name and 0 <= free <= total < 2**25 and total > 0:
                devices.append({"name": name[:100], "free_bytes": free * MIB, "total_bytes": total * MIB})
            if len(devices) == 8:
                break
    return {"status": "detected" if devices else ("not_available" if candidates else "not_tested"),
            "devices": devices}


def _models(address, endpoint: str) -> list:
    # Direct socket, no inherited proxy or redirects; callers accept only loopback.
    host, port = address
    connection = http.client.HTTPConnection("127.0.0.1" if host == "localhost" else host, port, timeout=1)
    try:
        connection.request("GET", endpoint, headers={"Accept": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Local Ollama could not report metadata.")
        raw = response.read(128_001)
        if len(raw) > 128_000:
            raise ValueError("Local Ollama metadata exceeded the read limit.")
        data = json.loads(raw)
        if not isinstance(data, dict) or not isinstance(data.get("models"), list):
            raise ValueError("Local Ollama metadata was not recognized.")
        return data["models"]
    finally:
        connection.close()


def _ollama(address, model: str, requested_context: int) -> dict:
    source = {"model": model, "review_context_tokens": requested_context, "status": "not_tested",
              "installed_size_bytes": None, "loaded_context_tokens": None, "loaded_vram_bytes": None}
    if address is None or address[0] not in {"localhost", "127.0.0.1", "::1"}:
        return source

    def find(endpoint):
        return next((row for row in _models(address, endpoint) if isinstance(row, dict)
                     and (str(row.get("name") or row.get("model") or "").casefold() == model.casefold())), None)

    def count(value):
        return value if type(value) is int and 0 <= value < 2**53 else None

    try:
        tag = find("/api/tags")
        source["status"] = "installed" if tag is not None else "not_installed"
        if tag is not None:
            source["installed_size_bytes"] = count(tag.get("size"))
    except (ValueError, OSError, http.client.HTTPException, RecursionError):
        source["status"] = "unavailable"
        return source
    if tag is not None:
        try:
            loaded = find("/api/ps")
            if loaded is not None:
                source.update(status="loaded", loaded_context_tokens=count(loaded.get("context_length")),
                              loaded_vram_bytes=count(loaded.get("size_vram")))
        except (ValueError, OSError, http.client.HTTPException, RecursionError):
            pass
    return source


def _collect(root: Path, address, model: str, tokens: int) -> dict:
    try:
        usage = shutil.disk_usage(root)
        disk = {"free_bytes": usage.free, "total_bytes": usage.total}
    except OSError:
        disk = {"free_bytes": None, "total_bytes": None}
    return {"checked_at": datetime.now(timezone.utc).isoformat(), "ram": _ram(), "soe_data_disk": disk,
            "nvidia": _nvidia(), "ollama": _ollama(address, model, tokens)}


def read_model_diagnostics(root: Path, address, model: str, tokens: int) -> dict | None:
    """Wait at most five seconds, never run overlapping probes or write files."""
    global _CACHE
    key = (root, address, model, tokens)

    def cached():
        with _CACHE_LOCK:
            if _CACHE and _CACHE[0] == key and time.monotonic() - _CACHE[1] < CACHE_SECONDS:
                return {**_CACHE[2], "whisper_cuda": {
                    "status": "not_tested",
                    "last_confirmed_cublas_fallback_at": _LAST_WHISPER_FALLBACK,
                }}
        return None

    result = cached()
    if result is not None:
        return result
    if not _BUSY.acquire(blocking=False):
        return None
    finished = threading.Event()

    def collect():
        global _CACHE
        try:
            result = _collect(root, address, model, tokens)
            with _CACHE_LOCK:
                _CACHE = (key, time.monotonic(), result)
        finally:
            _BUSY.release()
            finished.set()

    try:
        threading.Thread(target=collect, name="SOE-read-only-diagnostics", daemon=True).start()
    except RuntimeError:
        _BUSY.release()
        return None
    return cached() if finished.wait(5) else None
