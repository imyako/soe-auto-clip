"""Screen recording of the Studio playtest, and finding the director's magenta slate in it."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

FPS = 30
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _mac_screen_index() -> str:
    probe = subprocess.run(["ffmpeg", "-hide_banner", "-f", "avfoundation", "-list_devices", "true", "-i", ""],
                           capture_output=True, text=True, timeout=20)
    match = re.search(r"\[(\d+)\] Capture screen 0", probe.stderr)
    if not match:
        raise RuntimeError("macOS didn't list a screen to record. Allow Screen Recording for SOE in System Settings.")
    return match.group(1)


def capture_commands(target: Path, seconds: float) -> list[list[str]]:
    """Commands to try in order, best first."""
    encode = ["-t", f"{seconds:.1f}", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16",
              "-pix_fmt", "yuv420p", str(target)]
    if os.name == "nt":
        return [
            # Desktop Duplication: right size on scaled displays, light on the CPU.
            ["ffmpeg", "-nostdin", "-hide_banner", "-y", "-f", "lavfi", "-i",
             f"ddagrab=output_idx=0:framerate={FPS}:draw_mouse=0,hwdownload,format=bgra", *encode],
            ["ffmpeg", "-nostdin", "-hide_banner", "-y", "-f", "gdigrab", "-framerate", str(FPS),
             "-draw_mouse", "0", "-i", "desktop", *encode],
        ]
    if sys.platform == "darwin":
        return [["ffmpeg", "-nostdin", "-hide_banner", "-y", "-f", "avfoundation", "-framerate", str(FPS),
                 "-capture_cursor", "0", "-i", f"{_mac_screen_index()}:none", *encode]]
    raise RuntimeError("Recording works on Windows and macOS.")


class Recording:
    """One ffmpeg screen capture that stops by itself after `seconds`, or on stop()."""

    def __init__(self, target: Path, seconds: float) -> None:
        self.target, self.seconds = target, seconds
        self.process: subprocess.Popen | None = None
        self.log = target.with_suffix(".log")

    def start(self) -> None:
        errors = []
        for command in capture_commands(self.target, self.seconds):
            log = self.log.open("wb")
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                       stderr=log, creationflags=NO_WINDOW)
            try:
                code = process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process = process
                return
            log.close()
            errors.append(f"ffmpeg exited {code}")
        tail = self.log.read_text(errors="replace")[-400:] if self.log.exists() else ""
        raise RuntimeError("SOE couldn't start the screen recording. " + "; ".join(errors) + " " + tail)

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            try:
                self.process.stdin.write(b"q")  # ffmpeg finishes the file cleanly
                self.process.stdin.flush()
            except OSError:
                pass

    def wait(self) -> int:
        if not self.process:
            return 1
        try:
            return self.process.wait(timeout=self.seconds + 60)
        except subprocess.TimeoutExpired:
            self.process.kill()
            return self.process.wait()


def _magenta(frame: Any) -> Any:
    b, g, r = frame[:, :, 0].astype("int16"), frame[:, :, 1].astype("int16"), frame[:, :, 2].astype("int16")
    return (r > 200) & (b > 200) & (g < 70)


def find_slate(video: Path) -> dict[str, Any]:
    """Find the director's slate: where the game view is on screen, and when the first shot starts."""
    import cv2
    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        raise RuntimeError("SOE couldn't open the recording.")
    fps = capture.get(cv2.CAP_PROP_FPS) or FPS
    index, slate_box, last_slate, cut = 0, None, None, False
    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            small = frame[::4, ::4]
            mask = _magenta(small)
            box = None
            if float(mask.mean()) > 0.04:
                ys, xs = mask.nonzero()
                x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
                if mask[y0:y1, x0:x1].mean() > 0.92:  # a solid magenta rectangle, not magenta in a shot
                    box = (int(x0) * 4, int(y0) * 4, int(x1 - x0) * 4, int(y1 - y0) * 4)
            if box:
                slate_box, last_slate = box, index
            elif last_slate is not None:
                cut = True
                break  # the slate is over; the first shot is on screen
            index += 1
    finally:
        capture.release()
    if slate_box is None or last_slate is None:
        raise RuntimeError("SOE didn't see the magenta slate. Press Play in Studio while SOE is recording, "
                           "with the Studio window on the screen SOE records.")
    if not cut:
        raise RuntimeError("The recording ended before the first shot started.")
    x, y, w, h = slate_box
    x, y, w, h = x + 4, y + 4, w - 8, h - 8  # stay inside the slate's edge
    return {"start": (last_slate + 1) / fps, "x": x, "y": y, "w": w, "h": h, "fps": fps}
