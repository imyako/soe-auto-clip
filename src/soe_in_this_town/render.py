"""Turns the Studio recording, the narration and the captions into a 1080x1920 Short."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def vertical_crop(view: dict[str, Any]) -> tuple[int, int, int, int]:
    """The tallest 9:16 box centred in the game view, in even pixels."""
    w, h = int(view["w"]), int(view["h"])
    cw = min(w, h * 9 // 16)
    ch = min(h, cw * 16 // 9)
    cw, ch = cw - cw % 2, ch - ch % 2
    return cw, ch, int(view["x"]) + (w - cw) // 2, int(view["y"]) + (h - ch) // 2


def render_command(recording: Path, narration: str, captions: str, output: Path,
                   view: dict[str, Any], seconds: float) -> list[str]:
    cw, ch, x, y = vertical_crop(view)
    video = (f"[0:v]crop={cw}:{ch}:{x}:{y},scale=1080:1920:flags=lanczos,setsar=1,fps=30,"
             f"subtitles={captions}:original_size=1080x1920[v]")
    return [
        "ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-y",
        "-ss", f"{view['start']:.3f}", "-t", f"{seconds:.3f}", "-i", str(recording),
        "-i", narration,
        "-filter_complex", video + ";[1:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]",
        "-map", "[v]", "-map", "[a]", "-t", f"{seconds:.3f}",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(output),
    ]


def render(workdir: Path, recording: Path, output: Path, view: dict[str, Any], seconds: float) -> Path:
    # Captions and narration are named relative to the project folder, as SOE's GTA renders do,
    # so Windows drive letters never need escaping inside the filter.
    command = render_command(recording, "narration.wav", "captions.ass", output, view, seconds)
    result = subprocess.run(command, cwd=str(workdir), capture_output=True, text=True,
                            timeout=1800, creationflags=NO_WINDOW)
    if result.returncode != 0 or not output.is_file():
        raise RuntimeError("SOE couldn't render the video: " + (result.stderr or "")[-400:])
    return output
