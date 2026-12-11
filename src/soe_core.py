"""Python bridge to the optional native SOE Core executable."""
from __future__ import annotations

import json
import math
import os
import re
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


def _python_candidate_window_fallback(
    duration: float,
    clip_seconds: int,
    segments: list[dict[str, Any]],
    scene_times: list[float],
    audio_profile: dict[str, Any],
) -> list[dict[str, Any]]:
    """Compatibility implementation matching the native candidate-window builder."""
    duration = float(duration)
    clip_seconds = int(clip_seconds)
    if not math.isfinite(duration) or duration <= 0 or clip_seconds <= 0:
        raise ValueError("Candidate-window duration and clip length must be positive.")
    if duration <= clip_seconds:
        return []

    hop = max(10, min(18, clip_seconds // 3))
    max_start = int(duration - clip_seconds)
    starts = list(range(0, max_start + 1, hop))
    if not starts or starts[-1] != max_start:
        starts.append(max_start)

    safe_segments = []
    for row in segments:
        try:
            start = float(row["start"])
            end = float(row["end"])
            text = str(row.get("text") or "")
        except (KeyError, TypeError, ValueError):
            continue
        text = text.strip()
        if math.isfinite(start) and math.isfinite(end) and end > start and text:
            safe_segments.append({"start": start, "end": end, "text": text})
    safe_segments.sort(key=lambda row: row["start"])

    safe_scenes = sorted(
        float(value) for value in scene_times
        if isinstance(value, (int, float)) and math.isfinite(float(value))
    )
    rms = []
    for value in audio_profile.get("rms", []) if isinstance(audio_profile, dict) else []:
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            rms.append(number)
    try:
        p90 = float(audio_profile.get("p90") or 0.0) if isinstance(audio_profile, dict) else 0.0
    except (TypeError, ValueError):
        p90 = 0.0
    median = max(1.0, sorted(rms)[len(rms) // 2]) if rms else 1.0

    windows = []
    for index, start_value in enumerate(starts, 1):
        start = float(start_value)
        end = min(duration, start + clip_seconds)
        transcript = " ".join(
            row["text"] for row in safe_segments
            if row["end"] > start and row["start"] < end
        ).strip()
        cuts = sum(1 for timestamp in safe_scenes if start < timestamp < end)

        left = max(0, int(start))
        right = min(len(rms), max(left + 1, int(end) + 1))
        block = rms[left:right]
        audio_score = 0.0
        if block:
            average = sum(block) / len(block)
            peak = max(block)
            score = min(12.0, max(0.0, math.log2(max(1.0, peak / median)) * 3.0))
            score += min(5.0, max(0.0, (average / median - 1.0) * 2.0))
            if p90 > 0.0 and peak >= p90:
                score += 2.0
            audio_score = round(min(18.0, score), 1)

        windows.append({
            "id": index,
            "start": start,
            "end": end,
            "transcript": transcript,
            "scene_changes": cuts,
            "audio_score": audio_score,
        })
    return windows


def build_candidate_windows(
    duration: float,
    clip_seconds: int,
    segments: list[Any],
    scene_times: list[float],
    audio_profile: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Assemble sliding transcript/scene/audio windows in Rust when available."""
    profile = audio_profile if isinstance(audio_profile, dict) else {}
    normalized_segments = []
    for row in segments:
        try:
            if isinstance(row, dict):
                start, end, text_value = row.get("start", 0.0), row.get("end", 0.0), row.get("text", "")
            else:
                start, end, text_value = row.start, row.end, row.text
            normalized_segments.append({
                "start": float(start), "end": float(end), "text": str(text_value or "")
            })
        except (AttributeError, TypeError, ValueError):
            continue

    payload = {
        "duration": float(duration),
        "clip_seconds": int(clip_seconds),
        "segments": normalized_segments,
        "scene_times": [float(value) for value in scene_times],
        "audio_profile": {
            "rms": [float(value) for value in profile.get("rms", [])],
            "p90": float(profile.get("p90") or 0.0),
        },
    }
    executable = _engine_executable()
    if executable is not None:
        try:
            result = subprocess.run(
                [str(executable), "build-candidate-windows"],
                input=json.dumps(payload, ensure_ascii=False, allow_nan=False),
                check=True, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=45,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
            )
            windows = json.loads(result.stdout)
            expected_window_count = 0
            if float(duration) > int(clip_seconds):
                hop = max(10, min(18, int(clip_seconds) // 3))
                max_start = int(float(duration) - int(clip_seconds))
                expected_starts = list(range(0, max_start + 1, hop))
                if not expected_starts or expected_starts[-1] != max_start:
                    expected_starts.append(max_start)
                expected_window_count = len(expected_starts)
            valid = (
                isinstance(windows, list)
                and len(windows) == expected_window_count
                and all(
                    isinstance(row, dict)
                    and row.get("id") == index
                    and isinstance(row.get("start"), (int, float))
                    and math.isfinite(float(row["start"]))
                    and isinstance(row.get("end"), (int, float))
                    and math.isfinite(float(row["end"]))
                    and isinstance(row.get("transcript"), str)
                    and isinstance(row.get("scene_changes"), int)
                    and row["scene_changes"] >= 0
                    and isinstance(row.get("audio_score"), (int, float))
                    and 0.0 <= float(row["audio_score"]) <= 18.0
                    for index, row in enumerate(windows, 1)
                )
            )
            if valid:
                return windows
        except (
            OSError, subprocess.SubprocessError, json.JSONDecodeError,
            TypeError, ValueError, OverflowError,
        ):
            pass
    return _python_candidate_window_fallback(
        duration, clip_seconds, normalized_segments, scene_times, profile
    )


def score_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Score a batch in Rust first; use the matching Python implementation on failure."""
    if not candidates:
        return []
    payload = json.dumps(candidates, ensure_ascii=False)
    executable = _engine_executable()
    if executable is not None:
        try:
            result = subprocess.run(
                [str(executable), "score-candidates"],
                input=payload, check=True, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=30,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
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
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError, TypeError, ValueError):
            pass
    return [_python_score_candidate(candidate) for candidate in candidates]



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
                result = subprocess.run(
                    [str(native), "run-ffmpeg"],
                    input=json.dumps(payload, ensure_ascii=False),
                    capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=None,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
                )
                if result.returncode == 0:
                    details = json.loads(result.stdout)
                    returncode = int(details["returncode"])
                    stdout = str(details.get("stdout") or "")
                    stderr = str(details.get("stderr") or "")
                    return subprocess.CompletedProcess(args, returncode, stdout, stderr)
            except (
                OSError, subprocess.SubprocessError, json.JSONDecodeError,
                KeyError, TypeError, ValueError,
            ):
                pass

    options = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}
    return subprocess.run(
        args, cwd=str(cwd) if cwd else None,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        check=False, **options
    )


def engine_backend() -> str:
    return str(engine_status()["backend"])
