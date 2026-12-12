"""Local timestamped camera corroboration for the strict short-source recheck."""
from __future__ import annotations

import base64
import math
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from soe_core import check_process_cancelled


def meaningful_speech_spans(words: list[dict[str, Any]], duration: float) -> Iterator[tuple[float, float, str]]:
    """Yield up to three nonoverlapping beats that meet the same speech threshold."""
    items: list[tuple[float, float, str]] = []
    for word in words:
        try:
            start, end = float(word["start"]), float(word["end"])
            token = str(word["word"]).strip()
        except (KeyError, TypeError, ValueError):
            continue
        if (
            math.isfinite(start) and math.isfinite(end)
            and 0 <= start < end <= duration and re.search(r"[^\W\d_]", token)
        ):
            items.append((start, end, token))
    items.sort()
    attempts = 0
    previous_end = -1.0
    for index in range(len(items)):
        start = items[index][0]
        if start < previous_end:
            continue
        end, phrase = items[index][1], [items[index][2]]
        for begin, stop, token in items[index + 1:index + 20]:
            if begin - end > 0.8 or stop - start > 7:
                break
            end = max(end, stop)
            phrase.append(token)
            tokens = re.findall(r"[^\W\d_]+", " ".join(phrase).casefold())
            if len(phrase) >= 8 and len(set(tokens)) >= 5 and end - start >= 1.8:
                yield start, end, " ".join(phrase)
                attempts += 1
                if attempts >= 3:
                    return
                previous_end = end
                break


def meaningful_speech_span(words: list[dict[str, Any]], duration: float) -> tuple[float, float, str] | None:
    return next(meaningful_speech_spans(words, duration), None)


def camera_speech_storyboard(
    video: Path, span: tuple[float, float, str], region: dict[str, Any],
) -> tuple[str, list[float], set[int]] | None:
    """Require mouth-area changes during speech without relying on game pixels.

    Use a fixed median Haar face box from the preceding persistent camera
    check. Relative lower-vs-upper change rejects static cameras and large
    head/camera cuts. This is corroboration, not proof of speaker identity.
    """
    import cv2
    import numpy as np

    bounds = region.get("face_bounds")
    if not isinstance(bounds, list) or len(bounds) != 4:
        return None
    x, y, right, bottom = (int(v) for v in bounds)
    if x < 0 or y < 0 or right - x < 22 or bottom - y < 22:
        return None
    begin, end, _ = span
    times = [round(begin + (end - begin) * frac, 3) for frac in (.08, .24, .40, .56, .72, .88)]
    capture = cv2.VideoCapture(str(video))
    tiles, face_tiles, active = [], [], set()
    last_upper = last_lower = None
    try:
        if not capture.isOpened():
            raise OSError("The local video could not be opened for speech corroboration.")
        for index, timestamp in enumerate(times):
            check_process_cancelled()
            if not capture.set(cv2.CAP_PROP_POS_MSEC, timestamp * 1000.0):
                raise OSError("A speech-aligned facecam position could not be decoded.")
            ok, frame = capture.read()
            if not ok or frame is None or bottom > frame.shape[0] or right > frame.shape[1]:
                raise OSError("A speech-aligned facecam frame could not be decoded.")
            face = frame[y:bottom, x:right]
            gray = cv2.resize(cv2.cvtColor(face, cv2.COLOR_BGR2GRAY), (64, 64))
            upper = gray[12:32, 12:52].astype(np.int16)
            lower = gray[36:53, 13:51].astype(np.int16)
            if last_upper is not None and last_lower is not None:
                upper_delta = float(np.abs(upper - last_upper).mean())
                lower_diff = np.abs(lower - last_lower)
                if (
                    float(lower_diff.mean()) >= max(4.0, upper_delta * 1.7 + 2.0)
                    and float((lower_diff >= 12).mean()) >= .11
                ):
                    active.add(index + 1)
            last_upper, last_lower = upper, lower
            tile = cv2.resize(frame, (192, 108), interpolation=cv2.INTER_AREA)
            zoom = cv2.resize(face, (192, 136), interpolation=cv2.INTER_LINEAR)
            cv2.putText(tile, f"Frame {index + 1}: {timestamp:.2f}s", (3, 102),
                        cv2.FONT_HERSHEY_SIMPLEX, .39, (255, 255, 255), 1, cv2.LINE_AA)
            face_tiles.append(zoom)
            tiles.append(tile)
        check_process_cancelled()
    finally:
        capture.release()
    if len(active) < 2:
        return None
    board = np.concatenate([
        np.concatenate([np.concatenate([tiles[i], face_tiles[i]], axis=0) for i in (0, 1, 2)], axis=1),
        np.concatenate([np.concatenate([tiles[i], face_tiles[i]], axis=0) for i in (3, 4, 5)], axis=1),
    ], axis=0)
    ok, jpeg = cv2.imencode(".jpg", board, [int(cv2.IMWRITE_JPEG_QUALITY), 86])
    if not ok:
        raise OSError("The speech-aligned storyframes could not be encoded.")
    return base64.b64encode(jpeg.tobytes()).decode("ascii"), times, active
