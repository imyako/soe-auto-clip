"""Explicitly review a local live-action creator window, never a scan fallback."""
from __future__ import annotations

import argparse
import math
from pathlib import Path
import shutil
import tempfile
from urllib.parse import urlsplit

import soe_clip_factory as editor
from soe_core import check_process_cancelled
from soe_facecam import new_facecam_classifier

PROFILE = "streamer_irl"
SAMPLE_COUNT = 12


class IRLReviewDeclined(RuntimeError):
    """There was insufficient evidence to export the selected window."""


def dominant_face(detections, width: int, height: int):
    """Geometry only: no identity, recognition, or inference of who spoke."""
    qualified = []
    for x, y, w, h in detections:
        cx, cy = (x + w / 2) / width, (y + h / 2) / height
        if (0.13 <= w / width <= 0.85 and 0.12 <= h / height <= 0.85
                and 0.19 <= cx <= 0.81 and 0.14 <= cy <= 0.76):
            qualified.append((cx, cy, (w / width) * (h / height)))
    qualified.sort(key=lambda hit: hit[2], reverse=True)
    if not qualified or (len(qualified) > 1 and qualified[1][2] >= qualified[0][2] * 0.72):
        return None
    return qualified[0]


def persistent_human_framing(video: Path, start: float, end: float) -> bool:
    """Require a dominant face across the exact window; not proof of live action."""
    import cv2
    detector = new_facecam_classifier()
    capture = cv2.VideoCapture(str(video))
    try:
        if not capture.isOpened():
            return False
        hits = []
        for index in range(SAMPLE_COUNT):
            check_process_cancelled()
            at = start + (end - start) * ((index + 0.5) / SAMPLE_COUNT)
            if not capture.set(cv2.CAP_PROP_POS_MSEC, at * 1000):
                return False
            ok, frame = capture.read()
            if not ok or frame is None:
                return False
            height, width = frame.shape[:2]
            if min(height, width) < 160:
                return False
            scale = min(1.0, 768 / max(width, height))
            gray = cv2.cvtColor(cv2.resize(frame, None, fx=scale, fy=scale), cv2.COLOR_BGR2GRAY)
            h, w = gray.shape[:2]
            boxes = detector.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=6)
            hits.append(dominant_face(boxes, w, h))
        present = [hit for hit in hits if hit is not None]
        if len(present) < 9 or any(sum(hit is not None for hit in hits[i:i+4]) < 2 for i in (0, 4, 8)):
            return False
        # A crowd/pan where unrelated faces repeatedly replace each other is
        # uncertain. This compares framing, not faces or personal identities.
        for previous, current in zip(present, present[1:]):
            if (math.hypot(previous[0] - current[0], previous[1] - current[1]) > 0.35
                    or max(previous[2], current[2]) > 3 * min(previous[2], current[2])):
                return False
        return True
    finally:
        capture.release()


def local_vision_configured() -> bool:
    endpoint = urlsplit(editor.OLLAMA_URL)
    return (endpoint.scheme == "http" and endpoint.hostname in {"127.0.0.1", "::1", "localhost"}
            and not endpoint.username and not endpoint.password
            and bool(editor.OLLAMA_MODEL) and "cloud" not in editor.OLLAMA_MODEL.casefold()
            and "/" not in editor.OLLAMA_MODEL)


def export_selected_window(video: Path, start: float, end: float, output_root: Path) -> Path:
    """Export only after exact-window framing, timed speech and fresh model agreement."""
    video = video.expanduser().resolve(strict=True)
    if not video.is_file() or video.suffix.lower() not in editor.SUPPORTED_VIDEO:
        raise IRLReviewDeclined("Select a supported local video file; URLs are not accepted.")
    if not (math.isfinite(start) and math.isfinite(end) and start >= 0 and 5 <= end - start <= 60):
        raise IRLReviewDeclined("Select an exact 5–60 second window.")
    if not local_vision_configured():
        raise IRLReviewDeclined("A local Ollama vision model must already be installed.")
    if end > editor.ffprobe_duration(video):
        raise IRLReviewDeclined("The selected window extends beyond the local recording.")
    if not persistent_human_framing(video, start, end):
        raise IRLReviewDeclined("No persistent dominant human framing in the selected window.")
    span = end - start
    with tempfile.TemporaryDirectory(prefix="soe-irl-speech-") as temporary:
        audio = Path(temporary) / "selection.wav"
        editor.run_checked([
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{start:.3f}", "-i", str(video),
            "-t", f"{span:.3f}", "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000",
            "-c:a", "pcm_s16le", str(audio),
        ])
        segments, words, _ = editor._transcribe_local(audio, local_files_only=True)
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
    if len(captions) < 5 or sum(char.isalpha() for char in transcript) < 12:
        raise IRLReviewDeclined("Not enough timestamped speech in the selected window.")
    candidate = editor.Candidate(
        index=1, start=start, end=end, heuristic_score=0.0, ai_score=None, final_score=0.0,
        reason="Explicit local IRL review", transcript=transcript,
        style_tags=["streamer_reaction", PROFILE], audio_score=0.0,
    )
    editor.ask_ollama_to_rank([candidate], video=video, bounded_timeout=65.0, input_profile=PROFILE)
    if not editor.visual_candidate_is_acceptable(candidate) or candidate.visual_confidence < 0.82:
        raise IRLReviewDeclined("Fresh visual review could not verify a visible live-action reaction with matching speech.")
    check_process_cancelled()
    output_root.mkdir(parents=True, exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix="SOE_IRL_", dir=output_root))
    try:
        # Record the gate outcome, not free-form identity claims from the model.
        return editor.export_clip(
            video, candidate, captions, 1, output, input_profile=PROFILE,
            reaction_context={
                "profile": PROFILE, "persistent_human_framing": True, "timed_speech": True,
                "fresh_exact_window_review": True, "visual_confidence": candidate.visual_confidence,
            },
        )
    except BaseException:
        shutil.rmtree(output)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="Review and export an explicit local streamer IRL window.")
    parser.add_argument("source", type=Path)
    parser.add_argument("--start", type=float, required=True, help="Exact start time in seconds")
    parser.add_argument("--end", type=float, required=True, help="Exact end time in seconds")
    parser.add_argument("--output", type=Path, required=True, help="Parent folder for the standalone export")
    args = parser.parse_args()
    try:
        result = export_selected_window(args.source, args.start, args.end, args.output)
    except (RuntimeError, OSError, ValueError) as error:
        parser.exit(1, f"IRL review stopped: {error}\n")
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
