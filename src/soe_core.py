"""Python bridge to the optional native SOE Core executable."""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from enum import Enum
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Iterable

from soe_paths import SOURCE_ROOT


class ShortReviewOutcome(str, Enum):
    STANDARD_REVIEW = "standard_review"
    BUDGET_EXHAUSTED = "budget_exhausted"
    LOCAL_ENDPOINT_REQUIRED = "local_endpoint_required"
    NO_TIMED_WORDS = "no_timed_words"
    NO_MEANINGFUL_TIMED_SPAN = "no_meaningful_timed_span"
    NO_VERIFIED_CAMERA = "no_verified_camera"
    NO_CORROBORATING_MOUTH_MOTION = "no_corroborating_mouth_motion"
    MODEL_DECLINED = "model_declined"
    MODEL_UNAVAILABLE = "model_unavailable"
    CAMERA_UNAVAILABLE = "camera_unavailable"
    ACCEPTED = "accepted"
    CANCELLED = "cancelled"


class _ProcessControl(threading.local):
    def __init__(self) -> None:
        self.cancel_checker: Callable[[], bool] | None = None
        self.process_observer: Callable[[subprocess.Popen, bool], None] | None = None
        self.isolate_transcription = False
        self.scan_cuda_runtime_unavailable = False
        self.short_recheck_budget = 0
        self.short_review_observer: Callable[[ShortReviewOutcome], None] | None = None
        self.progress_reporter: Callable[[str], None] | None = None


_PROCESS_CONTROL = _ProcessControl()


def configure_process_control(*, cancel_checker=None, process_observer=None, progress_reporter=None, isolate_transcription=False, short_recheck_budget=0, short_review_observer=None) -> None:
    """Bind media cancellation to this scan worker, not independent editors."""
    _PROCESS_CONTROL.cancel_checker = cancel_checker
    _PROCESS_CONTROL.process_observer = process_observer
    _PROCESS_CONTROL.progress_reporter = progress_reporter
    _PROCESS_CONTROL.isolate_transcription = isolate_transcription
    _PROCESS_CONTROL.scan_cuda_runtime_unavailable = False
    _PROCESS_CONTROL.short_recheck_budget = max(0, min(2, short_recheck_budget))
    _PROCESS_CONTROL.short_review_observer = short_review_observer


def report_short_review(outcome: ShortReviewOutcome) -> None:
    """Emit one fixed, privacy-safe code to the owning scan, when configured."""
    observer = _PROCESS_CONTROL.short_review_observer
    if observer is not None:
        observer(outcome)


def short_recheck_available() -> bool:
    return _PROCESS_CONTROL.short_recheck_budget > 0


def take_short_recheck() -> bool:
    """Consume one of the owning automatic source scan's two optional reviews."""
    check_process_cancelled()
    if not short_recheck_available():
        return False
    _PROCESS_CONTROL.short_recheck_budget -= 1
    return True


def transcription_is_isolated() -> bool:
    return _PROCESS_CONTROL.isolate_transcription


def scan_cuda_runtime_unavailable() -> bool:
    return _PROCESS_CONTROL.isolate_transcription and _PROCESS_CONTROL.scan_cuda_runtime_unavailable


def note_scan_cuda_runtime_unavailable() -> None:
    if _PROCESS_CONTROL.isolate_transcription:
        _PROCESS_CONTROL.scan_cuda_runtime_unavailable = True


def report_process_progress(message: str) -> None:
    """Report real editing stages only to the owning worker's dashboard."""
    reporter = _PROCESS_CONTROL.progress_reporter
    if reporter is not None:
        reporter(message)


def capture_process_cancel_checker() -> Callable[[], bool]:
    """Capture the owner-thread checker for a dedicated monitoring helper."""
    return _PROCESS_CONTROL.cancel_checker or (lambda: False)


def check_process_cancelled() -> None:
    """Raise at safe boundaries when the owning scan has requested cancellation."""
    if _PROCESS_CONTROL.cancel_checker is not None and _PROCESS_CONTROL.cancel_checker():
        raise InterruptedError("Scan cancelled by user.")


def _stop_command_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, timeout=4, check=False)
        else:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
    except Exception:
        try: proc.kill()
        except Exception: pass


def _run_observed_command(
    args: list[str], *, cwd=None, input_text=None, timeout: float | None = None
) -> subprocess.CompletedProcess[str]:
    """Run an external media tool in a process group and poll cancellation/timeouts."""
    options: dict[str, Any] = {}
    if os.name == "nt":
        options["creationflags"] = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    else:
        options["start_new_session"] = True
    proc = subprocess.Popen(
        args, cwd=str(cwd) if cwd else None,
        stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        encoding="utf-8", errors="replace", **options,
    )
    if _PROCESS_CONTROL.process_observer:
        try: _PROCESS_CONTROL.process_observer(proc, True)
        except Exception: pass
    pending_input = input_text
    started = time.monotonic()
    try:
        while True:
            if _PROCESS_CONTROL.cancel_checker is not None and _PROCESS_CONTROL.cancel_checker():
                _stop_command_tree(proc)
                try: proc.communicate(timeout=2)
                except Exception: pass
                raise InterruptedError("Scan cancelled by user.")
            remaining = None if timeout is None else timeout - (time.monotonic() - started)
            if remaining is not None and remaining <= 0:
                _stop_command_tree(proc)
                try: proc.communicate(timeout=2)
                except Exception: pass
                raise subprocess.TimeoutExpired(args, timeout)
            wait_for = 0.25 if remaining is None else min(0.25, remaining)
            try:
                stdout, stderr = proc.communicate(input=pending_input, timeout=wait_for)
                # The Cancel endpoint may terminate this child between our loop's
                # first flag check and communicate() returning. Do not report that
                # forced exit as an ordinary failed render.
                if _PROCESS_CONTROL.cancel_checker is not None and _PROCESS_CONTROL.cancel_checker():
                    raise InterruptedError("Scan cancelled by user.")
                return subprocess.CompletedProcess(args, proc.returncode, stdout, stderr)
            except subprocess.TimeoutExpired:
                pending_input = None
    finally:
        if _PROCESS_CONTROL.process_observer:
            try: _PROCESS_CONTROL.process_observer(proc, False)
            except Exception: pass


def _run_tool_command(
    args: list[str], *, timeout: float | None, input_text: str | None = None, cwd=None
) -> subprocess.CompletedProcess[str]:
    """Run a checked tool command, making it interruptible during an active scan."""
    if _PROCESS_CONTROL.cancel_checker is not None:
        result = _run_observed_command(args, cwd=cwd, input_text=input_text, timeout=timeout)
        if result.returncode:
            raise subprocess.CalledProcessError(
                result.returncode, args, output=result.stdout, stderr=result.stderr
            )
        return result
    options = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}
    return subprocess.run(
        args, cwd=str(cwd) if cwd else None, input=input_text,
        check=True, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=timeout, **options,
    )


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
            result = _run_tool_command(command, timeout=20)
            rows = json.loads(result.stdout)
            if not isinstance(rows, list):
                raise ValueError("SOE Core returned an invalid scan result.")
            output: list[Path] = []
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row.get("path"), str):
                    raise ValueError("SOE Core returned an invalid media path.")
                output.append(Path(row["path"]))
            return output
        except InterruptedError:
            raise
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
            result = _run_tool_command(
                [str(executable), "probe-media", str(media_path)], timeout=30
            )
            details = json.loads(result.stdout)
            # Older local engine binaries lack the extended export QA fields.
            if (isinstance(details, dict) and isinstance(details.get("streams"), list)
                    and isinstance(details.get("format"), dict) and details["format"].get("format_name")):
                return details
        except InterruptedError:
            raise
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError, TypeError, ValueError):
            pass

    try:
        result = _run_tool_command(
            [
                "ffprobe", "-v", "error", "-show_entries",
                "format=duration,format_name:stream=codec_type,codec_name,width,height,sample_rate,channels,profile,pix_fmt,sample_aspect_ratio,field_order,r_frame_rate,avg_frame_rate,bit_rate",
                "-of", "json", str(media_path),
            ],
            timeout=30,
        )
        details = json.loads(result.stdout)
        if not isinstance(details, dict) or not isinstance(details.get("streams"), list):
            raise ValueError("FFprobe returned an invalid media description.")
        return details
    except InterruptedError:
        raise
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError, TypeError, ValueError) as exc:
        raise RuntimeError(f"Could not validate rendered media: {exc}") from exc



def _python_audio_profile(media_path: Path) -> dict[str, Any]:
    """Dependency-free PCM16 WAV fallback matching the Rust profiler."""
    import math
    import wave

    with wave.open(str(media_path), "rb") as wav:
        channels = wav.getnchannels()
        sample_width = wav.getsampwidth()
        sample_rate = wav.getframerate()
        frames = wav.getnframes()
        raw = wav.readframes(frames)
    if sample_width != 2:
        raise ValueError("Audio profiling currently supports 16-bit PCM WAV data.")
    if channels <= 0 or sample_rate <= 0:
        raise ValueError("Audio file has invalid channel or sample-rate metadata.")

    bytes_per_frame = channels * sample_width
    frame_count = len(raw) // bytes_per_frame
    frames_per_window = max(1, sample_rate)
    rms_values: list[float] = []
    peak_values: list[float] = []

    for frame_start in range(0, frame_count, frames_per_window):
        frame_end = min(frame_count, frame_start + frames_per_window)
        square_sum = 0.0
        peak = 0
        sample_count = 0
        for frame_index in range(frame_start, frame_end):
            channel_sum = 0
            for channel in range(channels):
                offset = frame_index * bytes_per_frame + channel * 2
                channel_sum += int.from_bytes(raw[offset:offset + 2], "little", signed=True)
            mono_sample = int(channel_sum / channels)
            square_sum += float(mono_sample * mono_sample)
            peak = max(peak, abs(mono_sample))
            sample_count += 1
        if sample_count:
            rms_values.append(math.sqrt(square_sum / sample_count))
            peak_values.append(float(peak))

    ordered = sorted(rms_values)
    if ordered:
        position = 0.9 * (len(ordered) - 1)
        lower = int(math.floor(position))
        upper = int(math.ceil(position))
        fraction = position - lower
        p90 = ordered[lower] * (1.0 - fraction) + ordered[upper] * fraction
    else:
        p90 = 0.0
    return {"rms": rms_values, "peak": peak_values, "p90": p90}


def audio_profile(path: str | Path) -> dict[str, Any]:
    """Compute one-second WAV RMS/peak windows in Rust, with a dependency-free Python fallback."""
    media_path = Path(path).expanduser()
    if not media_path.is_file():
        raise FileNotFoundError(f"Audio file not found: {media_path}")
    executable = _engine_executable()
    if executable is not None:
        try:
            result = _run_tool_command(
                [str(executable), "audio-profile", str(media_path)], timeout=60
            )
            details = json.loads(result.stdout)
            if (
                isinstance(details, dict)
                and isinstance(details.get("rms"), list)
                and isinstance(details.get("peak"), list)
                and len(details["rms"]) == len(details["peak"])
                and isinstance(details.get("p90"), (int, float))
            ):
                return details
        except InterruptedError:
            raise
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError, TypeError, ValueError):
            pass
    return _python_audio_profile(media_path)


_HOOK_TERMS = (
    "wait", "what", "bro", "look", "listen", "no way", "oh my god",
    "are you serious", "that's crazy", "thats crazy", "insane", "unbelievable",
    "i can't believe", "you won't believe", "watch this", "how did", "why did",
    "secret", "finally", "never", "every time", "actually", "caught", "exposed",
    "failed", "clutch", "craziest", "wild",
)
_PAYOFF_TERMS = (
    "because", "but then", "until", "turns out", "so i", "and then",
    "the reason", "that's why", "thats why", "it worked", "he said", "she said",
    "i realized", "we found", "and suddenly",
)
_FILLER_OPENERS = ("and ", "but ", "so ", "because ", "then ", "uh ", "um ")


def _python_score_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    """Deterministic compatibility scorer used only when the Rust core fails."""
    candidate_id = candidate.get("id", 0)
    transcript = candidate.get("transcript", "")
    lower = re.sub(r"\s+", " ", str(transcript).lower()).strip()
    words = re.findall(r"\b[\w']+\b", lower)
    count = len(words)
    if count < 12:
        return {"id": candidate_id, "score": 0.0, "reason": "Too little dialogue"}

    try:
        duration = max(float(candidate.get("duration", 1.0)), 1.0)
    except (TypeError, ValueError):
        duration = 1.0
    try:
        scene_changes = max(0, int(candidate.get("scene_changes", 0)))
    except (TypeError, ValueError):
        scene_changes = 0

    rate = count / duration * 60.0
    score = 35.0
    reasons: list[str] = []
    hook_hits = sum(term in lower for term in _HOOK_TERMS)
    payoff_hits = sum(term in lower for term in _PAYOFF_TERMS)
    questions = lower.count("?")
    exclamations = lower.count("!")
    second_person = sum(word in {"you", "your", "you're", "youre"} for word in words)
    repeated = len(set(words)) / max(count, 1)

    if hook_hits:
        score += min(20, 7 + 3 * (hook_hits - 1))
        reasons.append("strong hook language")
    if payoff_hits:
        score += min(12, 5 + 2 * (payoff_hits - 1))
        reasons.append("story/payoff language")
    if questions:
        score += min(8, questions * 3)
        reasons.append("curiosity/questions")
    if exclamations:
        score += min(5, exclamations * 1.5)
        reasons.append("high-energy phrasing")
    if second_person >= 3:
        score += 4
        reasons.append("direct audience address")
    if 85 <= rate <= 190:
        score += 12
        reasons.append("lively speech pace")
    elif 60 <= rate < 85 or 190 < rate <= 220:
        score += 6
    elif rate < 45:
        score -= 8
    if count >= 55:
        score += 5
    if count > 150:
        score -= 5
    if repeated > 0.88:
        score -= 5
    if lower.startswith(_FILLER_OPENERS):
        score -= 5
    if scene_changes:
        score += min(6, scene_changes * 1.2)
        reasons.append("visual scene changes")

    return {
        "id": candidate_id,
        "score": round(max(0.0, min(100.0, score)), 6),
        "reason": ", ".join(reasons) if reasons else "dialogue density and pacing",
    }


def score_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Score a batch in Rust first; use the matching Python implementation on failure."""
    if not candidates:
        return []
    payload = json.dumps(candidates, ensure_ascii=False)
    executable = _engine_executable()
    if executable is not None:
        try:
            result = _run_tool_command(
                [str(executable), "score-candidates"], timeout=30, input_text=payload
            )
            scored = json.loads(result.stdout)
            expected_ids = [candidate.get("id", 0) for candidate in candidates]
            actual_ids = (
                [row.get("id") for row in scored]
                if isinstance(scored, list) and all(isinstance(row, dict) for row in scored)
                else []
            )
            if (
                isinstance(scored, list)
                and len(scored) == len(candidates)
                and actual_ids == expected_ids
                and all(
                    isinstance(row, dict)
                    and isinstance(row.get("score"), (int, float))
                    and 0.0 <= float(row["score"]) <= 100.0
                    and isinstance(row.get("reason"), str)
                    for row in scored
                )
            ):
                return scored
        except InterruptedError:
            raise
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError, TypeError, ValueError):
            pass
    return [_python_score_candidate(candidate) for candidate in candidates]



def build_candidate_windows(
    segments: Iterable[dict[str, Any]],
    duration: float,
    clip_seconds: int,
    scene_times: Iterable[float],
    audio_profile: dict[str, Any] | None = None,
) -> list[dict[str, Any]] | None:
    """Build and score clip windows in Rust; return None for the Python fallback."""
    executable = _engine_executable()
    if executable is None:
        return None

    try:
        segment_rows = [
            {"start": float(segment.start), "end": float(segment.end), "text": str(segment.text)}
            if hasattr(segment, "start") else {
                "start": float(segment["start"]),
                "end": float(segment["end"]),
                "text": str(segment["text"]),
            }
            for segment in segments
        ]
        payload = {
            "segments": segment_rows,
            "duration": float(duration),
            "clip_seconds": int(clip_seconds),
            "scene_times": [float(value) for value in scene_times],
            "audio_profile": audio_profile or {"rms": [], "p90": 0.0},
        }
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        return None
    try:
        result = _run_tool_command(
            [str(executable), "build-candidate-windows"],
            timeout=45,
            input_text=json.dumps(payload, ensure_ascii=False),
        )
        rows = json.loads(result.stdout)
        if not isinstance(rows, list):
            return None
        previous_id = 0
        for row in rows:
            if not isinstance(row, dict):
                return None
            row_id = row.get("id")
            if (
                not isinstance(row_id, int) or row_id <= previous_id
                or not isinstance(row.get("start"), (int, float))
                or not isinstance(row.get("end"), (int, float))
                or not isinstance(row.get("transcript"), str)
                or not isinstance(row.get("scene_changes"), int)
                or not isinstance(row.get("audio_score"), (int, float))
                or not isinstance(row.get("score"), (int, float))
                or not 0.0 <= float(row["score"]) <= 100.0
                or not isinstance(row.get("reason"), str)
            ):
                return None
            previous_id = row_id
        return rows
    except InterruptedError:
        raise
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError, TypeError, ValueError, KeyError, AttributeError):
        return None


def run_ffmpeg_command(
    command: Iterable[str],
    cwd: str | Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Execute FFmpeg through Rust SOE Core first, with a Python subprocess fallback."""
    args = [str(part) for part in command]
    if not args:
        raise ValueError("FFmpeg command cannot be empty.")
    executable_name = Path(args[0]).name.casefold()
    if executable_name in {"ffmpeg", "ffmpeg.exe"}:
        native = _engine_executable()
        if native is not None:
            payload = {
                "args": args[1:],
                "cwd": str(Path(cwd).expanduser().resolve()) if cwd else None,
            }
            try:
                native_command = [str(native), "run-ffmpeg"]
                if _PROCESS_CONTROL.cancel_checker is None:
                    result = subprocess.run(
                        native_command,
                        input=json.dumps(payload, ensure_ascii=False),
                        capture_output=True, text=True,
                        encoding="utf-8", errors="replace", timeout=None,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
                    )
                else:
                    result = _run_observed_command(
                        native_command, input_text=json.dumps(payload, ensure_ascii=False)
                    )
                if result.returncode == 0:
                    details = json.loads(result.stdout)
                    returncode = int(details["returncode"])
                    stdout = str(details.get("stdout") or "")
                    stderr = str(details.get("stderr") or "")
                    return subprocess.CompletedProcess(args, returncode, stdout, stderr)
            except InterruptedError:
                raise
            except (
                OSError, subprocess.SubprocessError, json.JSONDecodeError,
                KeyError, TypeError, ValueError,
            ):
                pass

    if _PROCESS_CONTROL.cancel_checker is not None:
        return _run_observed_command(args, cwd=cwd)
    options = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}
    return subprocess.run(
        args, cwd=str(cwd) if cwd else None,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        check=False, **options
    )


def engine_backend() -> str:
    return str(engine_status()["backend"])
