"""Owned child for native Faster-Whisper work that can block in CUDA or decode."""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import wave

from soe_core import (
    _run_observed_command, check_process_cancelled, note_scan_cuda_runtime_unavailable,
    report_process_progress, scan_cuda_runtime_unavailable,
)

TRANSCRIPTION_TIMEOUT = 30 * 60
CUDA_RUNTIME_UNAVAILABLE = "cuda12_cublas_unavailable"
MAX_RESULT_BYTES = 16 * 1024 * 1024


def worker_command(audio: Path, folder: Path) -> list[str]:
    # Same executable in frozen builds, inheriting PyInstaller's extraction for
    # this short-lived worker. Do not launch the updater or a second GUI.
    command = [sys.executable]
    if not getattr(sys, "frozen", False):
        command.append(str(Path(__file__).with_name("soe_app.py")))
    return command + ["--soe-transcription-worker", str(audio.resolve()), str(folder)]


def worker_main(args: list[str]) -> int:
    if len(args) not in {2, 3} or args[2:] not in ([], ["--cpu-only"]):
        return 2
    audio, folder = map(Path, args[:2])
    smoke = args[0] == "--smoke"
    cpu_only = len(args) == 3
    if smoke and cpu_only:
        return 2
    if not (smoke or audio.is_absolute()) or not folder.is_dir():
        return 2
    # Windows windowed builds have no sys.stdout or sys.stderr. A private log
    # keeps print and native-library diagnostics away from the JSON protocol.
    with (folder / "worker.log").open("w", encoding="utf-8", buffering=1) as log:
        with redirect_stdout(log), redirect_stderr(log):
            try:
                if smoke:
                    import ctranslate2
                    from faster_whisper import WhisperModel
                    from faster_whisper.audio import decode_audio
                    audio = folder / "silence.wav"
                    with wave.open(str(audio), "wb") as wav:
                        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                        wav.writeframes(b"\x00\x00" * 1600)
                    if len(decode_audio(str(audio), sampling_rate=16000)) != 1600:
                        raise RuntimeError("Packaged worker could not decode synthetic audio.")
                    if not callable(WhisperModel) or not callable(ctranslate2.get_cuda_device_count):
                        raise RuntimeError("Packaged speech exports are missing.")
                    (folder / "smoke.ok").touch()
                    return 0
                from soe_clip_factory import _transcribe_local
                runtime_status = None

                def note_unavailable():
                    nonlocal runtime_status
                    runtime_status = CUDA_RUNTIME_UNAVAILABLE

                segments, words, language = _transcribe_local(
                    audio, cpu_only=cpu_only, on_cuda_runtime_unavailable=note_unavailable,
                )
                payload = {"segments": [asdict(row) for row in segments], "words": words,
                           "language": language, "cuda_runtime_status": runtime_status}
                staging = folder / "partial.json"
                staging.write_text(json.dumps(payload, allow_nan=False), encoding="utf-8")
                staging.replace(folder / "result.json")
                return 0
            except Exception as exc:
                print(f"Speech worker failed: {type(exc).__name__}: {str(exc)[:200]}")
                return 1


def read_result(file: Path):
    if not file.is_file() or file.stat().st_size > MAX_RESULT_BYTES:
        raise ValueError("Missing or oversized transcription result.")
    data = json.loads(file.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or set(data) != {"segments", "words", "language", "cuda_runtime_status"}:
        raise ValueError("Invalid transcription result.")
    if data["cuda_runtime_status"] not in (None, CUDA_RUNTIME_UNAVAILABLE):
        raise ValueError("Invalid transcription runtime status.")
    if not isinstance(data["language"], str) or not data["language"]:
        raise ValueError("Invalid transcription language.")

    def validate_rows(rows, field):
        if not isinstance(rows, list):
            raise ValueError("Invalid transcription rows.")
        for row in rows:
            if (not isinstance(row, dict) or set(row) != {"start", "end", field}
                    or not isinstance(row[field], str)
                    or any(type(row[k]) not in {int, float} or not math.isfinite(row[k]) for k in ("start", "end"))
                    or not 0 <= row["start"] <= row["end"]):
                raise ValueError("Invalid transcription row.")

    validate_rows(data["segments"], "text")
    validate_rows(data["words"], "word")
    return data["segments"], data["words"], data["language"], data["cuda_runtime_status"]


def transcribe_owned(audio: Path):
    check_process_cancelled()
    with tempfile.TemporaryDirectory(prefix="soe-transcribe-") as temporary:
        folder = Path(temporary)
        try:
            command = worker_command(audio, folder)
            if scan_cuda_runtime_unavailable():
                report_process_progress("Transcribing on CPU · NVIDIA CUDA library unavailable")
                command.append("--cpu-only")
            result = _run_observed_command(command, timeout=TRANSCRIPTION_TIMEOUT)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("Local transcription timed out. Source remains eligible for retry.") from exc
        check_process_cancelled()
        log_file = folder / "worker.log"
        if log_file.is_file() and log_file.stat().st_size <= 32 * 1024:
            print(log_file.read_text(encoding="utf-8", errors="replace").rstrip())
        if result.returncode != 0:
            raise RuntimeError(f"Local transcription worker exited ({result.returncode}). Source remains eligible for retry.")
        try:
            segments, words, language, runtime_status = read_result(folder / "result.json")
        except (OSError, ValueError, OverflowError) as exc:
            raise RuntimeError("Local transcription worker did not return a valid result.") from exc
        check_process_cancelled()
        if runtime_status == CUDA_RUNTIME_UNAVAILABLE:
            note_scan_cuda_runtime_unavailable()
            from soe_model_diagnostics import note_whisper_cuda_load_failure
            note_whisper_cuda_load_failure()
        return segments, words, language


def verify_transcription_worker() -> None:
    """Smoke the same executable's child dispatch and speech deps without a model download."""
    with tempfile.TemporaryDirectory(prefix="soe-transcribe-smoke-") as temporary:
        folder = Path(temporary)
        command = worker_command(Path("unused"), folder)
        command[-2] = "--smoke"
        result = _run_observed_command(command, timeout=60)
        if result.returncode != 0 or not (folder / "smoke.ok").is_file():
            log = folder / "worker.log"
            detail = log.read_text(encoding="utf-8", errors="replace")[-400:] if log.is_file() else ""
            raise RuntimeError(f"Packaged transcription worker could not start: {detail}")
