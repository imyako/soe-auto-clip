"""Print timestamp-only review leads from explicit local notes for one local video."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from soe_core import _run_tool_command
from soe_review_leads import MAX_NOTE_BYTES, parse_review_leads


VIDEO_DEMUXERS = {
    ".mp4": "mov", ".mov": "mov", ".m4v": "mov", ".mkv": "matroska",
    ".webm": "matroska", ".avi": "avi",
}


def local_video_duration(path: Path) -> float:
    # A file extension alone doesn't prevent FFprobe from interpreting a
    # renamed playlist or indirect URL. Force a video container and file I/O.
    result = _run_tool_command([
        "ffprobe", "-v", "quiet", "-protocol_whitelist", "file",
        "-f", VIDEO_DEMUXERS[path.suffix.lower()], "-i", str(path.resolve()),
        "-show_entries", "stream=codec_type:format=duration", "-of", "json",
    ], timeout=20)
    try:
        payload = json.loads(result.stdout)
        if not any(stream.get("codec_type") == "video" for stream in payload["streams"]):
            raise ValueError
        return float(payload["format"]["duration"])
    except (AttributeError, KeyError, TypeError, ValueError):
        raise RuntimeError("No valid local video timeline.") from None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "Write one M:SS or H:MM:SS timestamp at the beginning of each UTF-8 note. "
        "Use notes for this exact cut of the video. These are manual seek points "
        "only, not clips, model input, or training data."
    ))
    parser.add_argument("video", type=Path, help="local video whose timeline the notes refer to")
    parser.add_argument("--notes", type=Path, required=True, help="local timestamp notes file")
    args = parser.parse_args(argv)
    if not args.video.is_file() or args.video.suffix.lower() not in VIDEO_DEMUXERS:
        parser.error("video must be a supported local media file, not a URL")
    if not args.notes.is_file() or args.notes.suffix.lower() != ".txt":
        parser.error("notes must be a local .txt file")
    try:
        with args.notes.open("rb") as stream:
            notes = stream.read(MAX_NOTE_BYTES + 1)
        duration = local_video_duration(args.video)
        leads = parse_review_leads(notes, duration)
    except ValueError as exc:
        parser.error(str(exc))
    except (OSError, RuntimeError, subprocess.SubprocessError):
        # Do not expose the input path or any note text to terminal history.
        parser.error("Could not read the notes or probe the local video.")
    print(json.dumps({
        "kind": "manual_review_leads",
        "source_duration_seconds": duration,
        "timestamps_seconds": leads.timestamps_seconds,
        "truncated": leads.truncated,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
