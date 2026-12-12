"""Explicit local real-life review (selected window or bounded automatic search)."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit

import soe_clip_factory as editor
from soe_core import check_process_cancelled, report_process_progress

PROFILE = "streamer_irl"
AUTOMATIC_IRL_MIN_SECONDS = 12.0
AUTOMATIC_IRL_MAX_SOURCE_SECONDS = 30 * 60
AUTOMATIC_IRL_MAX_WINDOWS = 2
AUTOMATIC_IRL_SAMPLE_LIMIT = 120


class IRLReviewDeclined(RuntimeError):
    """There was insufficient evidence to export the selected window."""


def local_vision_configured() -> bool:
    endpoint = urlsplit(editor.OLLAMA_URL)
    return (endpoint.scheme == "http" and endpoint.hostname in {"127.0.0.1", "::1", "localhost"}
            and not endpoint.username and not endpoint.password
            and bool(editor.OLLAMA_MODEL) and "cloud" not in editor.OLLAMA_MODEL.casefold()
            and "/" not in editor.OLLAMA_MODEL)


def optional_speech_context(video: Path, start: float, end: float, *, has_audio: bool):
    """Keep timed captions when available. Dialogue and models do not gate IRL."""
    if not has_audio:
        return "", []
    span = end - start
    try:
        with tempfile.TemporaryDirectory(prefix="soe-irl-speech-") as temporary:
            audio = Path(temporary) / "selection.wav"
            editor.run_checked([
                "ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{start:.3f}", "-i", str(video),
                "-t", f"{span:.3f}", "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000",
                "-c:a", "pcm_s16le", str(audio),
            ])
            segments, words, _ = editor._transcribe_local(audio, local_files_only=True)
    except InterruptedError:
        raise
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        print("Local speech context unavailable; continuing with the visual evidence only.")
        return "", []
    transcript = " ".join(row.text for row in segments
                          if math.isfinite(row.start) and math.isfinite(row.end)
                          and 0 <= row.start < row.end <= span + 0.05).strip()
    captions = [
        {"word": word["word"], "start": start + float(word["start"]),
         "end": start + min(span, float(word["end"]))}
        for word in words
        if (str(word.get("word", "")).strip() and 0 <= float(word["start"])
            < float(word["end"]) <= span + 0.05 and float(word["start"]) < span)
    ]
    return transcript, captions


def export_selected_window(video: Path, start: float, end: float, output_root: Path) -> Path:
    """Export only after fresh, complete visuals establish a coherent real-life event."""
    video = video.expanduser().resolve(strict=True)
    if not video.is_file() or video.suffix.lower() not in editor.SUPPORTED_VIDEO:
        raise IRLReviewDeclined("Select a supported local video file; URLs are not accepted.")
    if not (math.isfinite(start) and math.isfinite(end) and start >= 0 and 5 <= end - start <= 60):
        raise IRLReviewDeclined("Select an exact 5–60 second window.")
    if not local_vision_configured():
        raise IRLReviewDeclined("A local Ollama vision model must already be installed.")
    if end > editor.ffprobe_duration(video):
        raise IRLReviewDeclined("The selected window extends beyond the local recording.")
    source_info = editor.read_render_source_info(video)
    transcript, captions = optional_speech_context(
        video, start, end, has_audio=bool(source_info and source_info.has_audio)
    )
    candidate = editor.Candidate(
        index=1, start=start, end=end, heuristic_score=0.0, ai_score=None, final_score=0.0,
        reason="Explicit local IRL review", transcript=transcript,
        style_tags=[PROFILE], audio_score=0.0,
    )
    editor.ask_ollama_to_rank([candidate], video=video, bounded_timeout=65.0, input_profile=PROFILE)
    if (candidate.visual_category != editor.IRL_ACCEPT_CATEGORY or candidate.visual_confidence < 0.82
            or not candidate.visual_reason.strip()):
        raise IRLReviewDeclined("Fresh visual review could not verify one visible real-life event from setup through payoff.")
    check_process_cancelled()
    output_root.mkdir(parents=True, exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix="SOE_IRL_", dir=output_root))
    try:
        # Record the gate outcome, not free-form identity claims from the model.
        return editor.export_clip(
            video, candidate, captions, 1, output, input_profile=PROFILE, source_info=source_info,
            reaction_context={
                "profile": PROFILE, "visible_setup_action_payoff": True,
                "speech_captions_available": bool(captions), "fresh_exact_window_review": True, "visual_confidence": candidate.visual_confidence,
            },
        )
    except BaseException:
        shutil.rmtree(output)
        raise


def measure_motion(video: Path, duration: float) -> list[tuple[float, float]]:
    """Read a bounded set of full-image samples, without recognizing any faces."""
    import cv2
    import numpy as np

    count = min(AUTOMATIC_IRL_SAMPLE_LIMIT, max(8, math.ceil(duration / 2.5)))
    capture = cv2.VideoCapture(str(video))
    previous = None
    decoded = 0
    motion = []
    try:
        if not capture.isOpened():
            raise RuntimeError("IRL motion preview could not open the local source.")
        for index in range(count):
            check_process_cancelled()
            timestamp = duration * (index + .5) / count
            if not capture.set(cv2.CAP_PROP_POS_MSEC, timestamp * 1000):
                previous = None
                continue
            ok, frame = capture.read()
            if not ok or frame is None:
                previous = None
                continue
            decoded += 1
            preview = cv2.resize(frame, (96, 54), interpolation=cv2.INTER_AREA)
            preview = cv2.GaussianBlur(preview, (5, 5), 0)
            if previous is not None:
                delta = cv2.absdiff(previous, preview).max(axis=2)
                motion.append((timestamp, float(np.count_nonzero(delta > 12) / delta.size)))
            previous = preview
    finally:
        capture.release()
    if decoded < math.ceil(count * .8):
        raise RuntimeError("IRL motion preview could not decode enough samples of this source.")
    return motion


def nominate_journeys(
    duration: float, motion: list[tuple[float, float]], profile: dict,
) -> list[tuple[float, float, float]]:
    """Rank distinct chronological ranges using activity, not title/person/known timestamps."""
    if not math.isfinite(duration) or duration < AUTOMATIC_IRL_MIN_SECONDS:
        return []
    span = min(duration, 36.0)
    proposals = {}
    for timestamp, change in motion:
        if not (math.isfinite(timestamp) and math.isfinite(change) and 0 < timestamp < duration and change >= .005):
            continue
        start = round(max(0., min(timestamp - span * .44, duration - span)), 3)
        end = round(min(duration, start + span), 3)
        # Don't simply nominate the loudest frame or a large hard cut. Score
        # evidence of motion distributed across setup/action/payoff instead.
        parts = [0.0, 0.0, 0.0]
        for at, amount in motion:
            if start <= at < end and math.isfinite(amount):
                part = min(2, int((at - start) * 3 / span))
                parts[part] = max(parts[part], min(.35, amount))
        if sum(value >= .005 for value in parts) < 2:
            continue
        activity = 48 * (sum(parts) + .5 * min(parts))
        score = round(activity + .35 * editor.score_audio_window(profile, start, end), 2)
        proposals[(start, end)] = max(score, proposals.get((start, end), 0))
    chosen = []
    for (start, end), score in sorted(proposals.items(), key=lambda item: (-item[1], item[0][0])):
        if any(start < other_end and end > other_start for other_start, other_end, _ in chosen):
            continue
        chosen.append((start, end, score))
        if len(chosen) == AUTOMATIC_IRL_MAX_WINDOWS:
            break
    return chosen


def export_automatic_journey(
    video: Path, output: Path, *, source_metadata: dict | None = None,
) -> Path:
    """Find and export at most one fully reviewed journey from exactly one file."""
    video = video.expanduser().resolve(strict=True)
    if not video.is_file() or video.suffix.lower() not in editor.SUPPORTED_VIDEO:
        raise RuntimeError("Select one supported local video to review.")
    if not local_vision_configured():
        raise RuntimeError("IRL review requires an already installed local vision model.")
    duration = editor.ffprobe_duration(video)
    if not math.isfinite(duration) or not AUTOMATIC_IRL_MIN_SECONDS <= duration <= AUTOMATIC_IRL_MAX_SOURCE_SECONDS:
        raise RuntimeError("Automatic IRL review accepts a completed source from 12 seconds to 30 minutes.")
    source_info = editor.read_render_source_info(video)
    report_process_progress("Finding chronological IRL activity in this video")
    motion = measure_motion(video, duration)
    if not motion or not any(change >= .005 for _, change in motion):
        raise IRLReviewDeclined("No visible IRL action could be nominated from this video.")
    profile = {}
    if source_info and source_info.has_audio:
        try:
            with tempfile.TemporaryDirectory(prefix="soe-irl-energy-") as temp:
                path = Path(temp) / "energy.wav"
                editor.extract_audio(video, path)
                profile = editor.read_audio_energy_profile(path)
        except InterruptedError:
            raise
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            pass  # Audio is optional and never substitutes for visible action.
    proposals = nominate_journeys(duration, motion, profile)
    if not proposals:
        raise IRLReviewDeclined("No chronological IRL setup, action and payoff window could be nominated.")
    unavailable = False
    for index, (start, end, score) in enumerate(proposals, 1):
        check_process_cancelled()
        report_process_progress(f"Reviewing IRL journey {index}/{len(proposals)} with six exact frames")
        candidate = editor.Candidate(
            index=index, start=start, end=end, heuristic_score=score, ai_score=None, final_score=0.0,
            reason="Automatic IRL nomination from chronological visual and audio activity",
            transcript="", style_tags=[PROFILE], audio_score=0.0,
        )
        editor.ask_ollama_to_rank([candidate], video=video, bounded_timeout=65., input_profile=PROFILE)
        check_process_cancelled()
        if candidate.visual_category == "unverified":
            unavailable = True
        if (candidate.visual_category != editor.IRL_ACCEPT_CATEGORY or candidate.visual_confidence < .82
                or not candidate.visual_reason.strip()):
            continue
        transcript, captions = optional_speech_context(
            video, start, end, has_audio=bool(source_info and source_info.has_audio),
        )
        candidate.transcript = transcript
        report_process_progress("Rendering one verified IRL journey")
        output.mkdir(parents=True, exist_ok=True)
        manifest = output / "selected_clips.json"
        previous = editor.existing_edits(manifest)
        result = editor.export_clip(
            video, candidate, captions, 1, output, input_profile=PROFILE, source_info=source_info,
            reaction_context={
                "profile": PROFILE, "automatic_nomination": True, "visible_setup_action_payoff": True,
                "speech_captions_available": bool(captions), "fresh_exact_window_review": True,
                "visual_confidence": candidate.visual_confidence,
            },
        )
        check_process_cancelled()
        report = json.loads(result.with_suffix(".render.json").read_text(encoding="utf-8"))
        staged = manifest.with_suffix(".tmp")
        staged.write_text(json.dumps([{
            "file": str(result), "clip_id": f"soe_{editor.source_segment_fingerprint(video, candidate)[:24]}",
            "start": start, "end": end, "source": source_metadata or {"platform": "Local"},
            "captions_file": report.get("captions_srt"), "edit_recipe": report.get("edit_recipe"),
            "technical_qa": report.get("technical_qa"), "music": report.get("music"),
            "transcript": transcript, "style_tags": [PROFILE], "visual_category": candidate.visual_category,
            "visual_confidence": candidate.visual_confidence, "visual_reason": candidate.visual_reason,
            "editorial_potential_score": candidate.final_score, "reason": candidate.reason,
        }], indent=2, ensure_ascii=False), encoding="utf-8")
        staged.replace(manifest)
        editor.record_committed_exports(manifest, previous)
        return result
    if unavailable:
        raise RuntimeError("Local IRL visual review was incomplete. No unverified clip was exported.")
    raise IRLReviewDeclined("Local vision could not verify one visible real-life journey through payoff.")



def main() -> int:
    parser = argparse.ArgumentParser(description="Review and export an explicit local streamer IRL window.")
    parser.add_argument("source", type=Path)
    parser.add_argument("--start", type=float, help="Exact start time in seconds")
    parser.add_argument("--end", type=float, help="Exact end time in seconds")
    parser.add_argument("--auto", action="store_true", help="Find one real-life story from the local recording")
    parser.add_argument("--output", type=Path, required=True, help="Parent folder for the standalone export")
    args = parser.parse_args()
    if args.auto == (args.start is not None or args.end is not None) or (args.start is None) != (args.end is None):
        parser.error("Choose --auto alone, or supply both --start and --end.")
    try:
        if args.auto:
            args.output.mkdir(parents=True, exist_ok=True)
            output = Path(tempfile.mkdtemp(prefix="SOE_IRL_AUTO_", dir=args.output))
            result = export_automatic_journey(args.source, output)
        else:
            result = export_selected_window(args.source, args.start, args.end, args.output)
    except (RuntimeError, OSError, ValueError) as error:
        parser.exit(1, f"IRL review stopped: {error}\n")
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
