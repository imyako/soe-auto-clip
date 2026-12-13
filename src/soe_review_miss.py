"""One local, in-memory case from the scan's conclusive facecam check."""
from __future__ import annotations

import secrets
import threading
from contextlib import contextmanager

REASON = "The local facecam check did not verify a persistent corner camera or a separated side camera in this window."
MAX_IMAGE_BYTES = 96 * 1024
_scope = threading.local()
_lock = threading.Lock()
_latest = None


def clear() -> None:
    global _latest
    with _lock:
        _latest = None


@contextmanager
def capture():
    draft = {}
    try:
        _scope.draft = draft
        yield draft
    finally:
        del _scope.draft


def capture_active() -> bool:
    return getattr(_scope, "draft", None) is not None


def record_no_camera(start: float, end: float, count: int, frames: list) -> None:
    draft = getattr(_scope, "draft", None)
    if draft is None:
        return
    # Report only the candidate and frames actually read by the facecam verifier.
    draft.clear()
    draft.update(start_seconds=round(start, 2), end_seconds=round(end, 2), checked_frames=count,
                 frame_times=[], sample_stage="Facecam verification", category="No verified creator facecam",
                 reason=REASON, _image=None)
    if not frames:
        return
    try:
        import cv2
        import numpy as np

        tiles = [image for _, image in frames[:4]]
        if len(tiles) % 2:
            tiles.append(np.zeros_like(tiles[0]))
        sheet = np.vstack([np.hstack(tiles[i:i + 2]) for i in range(0, len(tiles), 2)])
        ok, jpeg = cv2.imencode(".jpg", sheet, [cv2.IMWRITE_JPEG_QUALITY, 69])
        if ok and 0 < jpeg.nbytes <= MAX_IMAGE_BYTES:
            draft["_image"] = jpeg.tobytes()
            draft["frame_times"] = [round(seconds, 2) for seconds, _ in frames[:4]]
    except Exception:
        # Evidence is best-effort and must never change an editorial verdict.
        return


def publish(draft: dict, platform: str) -> None:
    global _latest
    if not draft or platform not in {"YouTube", "Twitch"}:
        return
    with _lock:
        _latest = {**draft, "platform": platform, "case_id": secrets.token_hex(8)}


def summary() -> dict | None:
    with _lock:
        if _latest is None:
            return None
        return {**{key: value for key, value in _latest.items() if key != "_image"}, "has_image": bool(_latest["_image"])}


def image(case_id: str) -> bytes | None:
    with _lock:
        if _latest is not None and _latest["case_id"] == case_id:
            return _latest["_image"]
        return None
