from __future__ import annotations

import math
import statistics
from enum import Enum
from pathlib import Path
from typing import Any

from soe_core import check_process_cancelled


class FacecamUnavailableError(RuntimeError):
    """The detector cannot give a trustworthy presence/absence result."""


class FacecamEvidenceIncompleteError(RuntimeError):
    """The source did not decode enough samples for a conclusive rejection."""


class NoVerifiedCreatorFacecam(RuntimeError):
    """Strict, completed facecam inspection found no eligible corner camera."""


class ContentRejection(Enum):
    NO_VERIFIED_CORNER_FACECAM = "no_verified_corner_facecam"
    NO_VERIFIED_REACTION = "no_verified_reaction"

    def __bool__(self) -> bool:
        # Keep existing callers' success/failure checks while allowing the
        # scanner to distinguish this one conclusive content result.
        return False


def new_facecam_classifier():
    """Load the OpenCV Haar detector or surface a repairable dependency error."""
    repair = " Reinstall SOE with the repaired OpenCV runtime, then retry."
    try:
        import cv2
        classifier = cv2.CascadeClassifier
        cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        if not cascade_path.is_file():
            raise OSError("Haar cascade data is missing")
        detector = classifier(str(cascade_path))
        if detector.empty():
            raise OSError("Haar cascade could not be initialized")
    except InterruptedError:
        raise
    except (ImportError, AttributeError, OSError) as exc:
        raise FacecamUnavailableError(
            f"Creator facecam verification is unavailable: OpenCV face detector or Haar data is missing ({exc})." + repair
        ) from exc
    except Exception as exc:
        raise FacecamUnavailableError(
            "Creator facecam verification is unavailable: the OpenCV face detector could not initialize." + repair
        ) from exc
    return detector


def is_corner_facecam_detection(
    x: float, y: float, face_width: float, face_height: float,
    frame_width: float, frame_height: float,
) -> bool:
    """Reject ordinary gameplay faces; accept only small, corner-positioned webcam faces."""
    if frame_width <= 0 or frame_height <= 0:
        return False
    width_ratio = face_width / frame_width
    height_ratio = face_height / frame_height
    center_x = (x + face_width / 2.0) / frame_width
    center_y = (y + face_height / 2.0) / frame_height
    small_face = 0.03 <= width_ratio <= 0.20 and 0.04 <= height_ratio <= 0.25
    corner_position = (
        (center_x <= 0.32 or center_x >= 0.68)
        and (center_y <= 0.40 or center_y >= 0.60)
    )
    return small_face and corner_position


def _side_panel_bounds(gray, x: int, y: int, fw: int, fh: int) -> tuple[int, int, int, int] | None:
    """Find a strong, tall vertical seam separating an edge panel from gameplay."""
    import numpy as np

    height, width = gray.shape
    mid_y = y + fh // 2
    center_x = (x + fw / 2.0) / width
    if not (0.03 <= fw / width <= 0.26 and 0.05 <= fh / height <= 0.48):
        return None
    if 0.32 < center_x < 0.68:
        return None
    right = center_x >= 0.68
    view = gray[:, ::-1] if right else gray
    face_right = width - x if right else x + fw
    begin = max(int(width * 0.13), face_right + max(4, int(fw * 0.10)))
    end = min(width - 4, int(width * 0.50))
    if begin >= end:
        return None

    # Compare pixels straddling each potential interior seam. A face near an
    # edge is not evidence on its own, nor is a little edge around its eyes.
    step = max(4, height // 48)
    look = max(int(fh * 0.7), int(height * 0.09))
    lo, hi = max(0, mid_y - look), min(height, mid_y + look)
    left = view[lo:hi, begin - 2:end - 2].astype(np.int16)
    delta = np.abs(left - view[lo:hi, begin + 2:end + 2])
    support = (delta >= 23).mean(axis=0)
    seam = begin + int(np.argmax(support))
    if float(support[seam - begin]) < 0.68:
        return None
    strong = np.abs(view[:, seam - 2].astype(np.int16) - view[:, seam + 2]) >= 23
    top, bottom = mid_y, mid_y
    while top > 0 and float(strong[max(0, top - step):top].mean()) >= 0.55:
        top = max(0, top - step)
    while bottom < height and float(strong[bottom:min(height, bottom + step)].mean()) >= 0.55:
        bottom = min(height, bottom + step)
    if bottom - top < max(int(height * 0.20), int(fh * 1.3)):
        return None
    if top > y + int(fh * 0.1) or bottom < y + int(fh * 0.9):
        return None
    pad = 3  # crop inside the seam, not across it
    return (width - seam + pad, top, width, bottom) if right else (0, top, seam - pad, bottom)


def detect_facecam_region(
    video: Path,
    *,
    start_seconds: float = 0.0,
    end_seconds: float | None = None,
    sample_count: int = 16,
    allow_side_layout: bool = False,
) -> dict[str, Any] | None:
    """Find a persistent corner webcam overlay, not a face anywhere in gameplay.

    A face must be small, repeatedly visible in the same screen corner, and
    present in at least half the sampled frames. This deliberately rejects
    centered cutscene characters and ordinary full-screen story footage.
    A verified creator candidate can also use a separated, stable side panel
    within its own time window. Return crop bounds or None on complete absence.
    A read/metadata problem is not a conclusive content verdict.
    """
    if sample_count < 4:
        raise ValueError("Facecam verification requires at least four samples.")
    check_process_cancelled()
    detector = new_facecam_classifier()
    import cv2
    import soe_review_miss

    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        capture.release()
        raise FacecamEvidenceIncompleteError("Could not open the source video for facecam verification.")

    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if fps <= 0 or frame_count <= 0:
            raise FacecamEvidenceIncompleteError("Source has no usable frame timing for facecam verification.")
        duration = frame_count / fps
        start = max(0.0, min(float(start_seconds), duration))
        end = duration if end_seconds is None else max(start, min(float(end_seconds), duration))
        if end - start < 2.0:
            raise FacecamEvidenceIncompleteError("Source window is too short for reliable facecam verification.")

        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        if width < 160 or height < 120:
            raise FacecamEvidenceIncompleteError("Source resolution is too low for reliable facecam verification.")

        times = [
            start + (end - start) * (index + 0.5) / max(1, sample_count)
            for index in range(sample_count)
        ]
        detections: list[dict[str, Any]] = []
        successful_samples = 0
        review_frames = []
        review_indices = ({min(sample_count - 1, math.floor(sample_count * f))
                           for f in (0.125, 0.375, 0.625, 0.875)}
                          if soe_review_miss.capture_active() else set())
        scale = min(1.0, 960.0 / width)

        for frame_index, timestamp in enumerate(times):
            check_process_cancelled()
            if not capture.set(cv2.CAP_PROP_POS_MSEC, timestamp * 1000.0):
                continue
            ok, frame = capture.read()
            if not ok or frame is None:
                continue
            successful_samples += 1
            if frame_index in review_indices:
                try:
                    # Downscale the original full frame without cropping the corners.
                    import numpy as np
                    h, w = frame.shape[:2]
                    ratio = min(192 / w, 108 / h)
                    thumb = cv2.resize(frame, (max(1, round(w * ratio)), max(1, round(h * ratio))),
                                       interpolation=cv2.INTER_AREA)
                    padded = np.zeros((108, 192, 3), dtype=np.uint8)
                    dy, dx = (108 - thumb.shape[0]) // 2, (192 - thumb.shape[1]) // 2
                    padded[dy:dy + thumb.shape[0], dx:dx + thumb.shape[1]] = thumb
                    observed = float(capture.get(cv2.CAP_PROP_POS_MSEC) or 0) / 1000.0
                    # Some decoders report zero even after seeking; use the actual requested sampling offset then.
                    review_frames.append((observed if observed > 0 else timestamp, padded))
                except Exception:
                    pass
            if scale < 1.0:
                frame = cv2.resize(
                    frame,
                    (max(1, int(width * scale)), max(1, int(height * scale))),
                    interpolation=cv2.INTER_AREA,
                )
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            found = detector.detectMultiScale(
                gray,
                scaleFactor=1.08,
                minNeighbors=5,
                flags=cv2.CASCADE_SCALE_IMAGE,
                minSize=(26, 26),
            )
            if len(found) == 0:
                continue

            inv_scale = 1.0 / scale
            sample_height, sample_width = frame.shape[:2]
            for x, y, face_width, face_height in found:
                panel = (
                    _side_panel_bounds(gray, int(x), int(y), int(face_width), int(face_height))
                    if allow_side_layout else None
                )
                record = {
                    "frame": float(frame_index),
                    "cx": (float(x) + float(face_width) / 2.0) * inv_scale,
                    "cy": (float(y) + float(face_height) / 2.0) * inv_scale,
                    "w": float(face_width) * inv_scale,
                    "h": float(face_height) * inv_scale,
                }
                if is_corner_facecam_detection(
                    float(x), float(y), float(face_width), float(face_height),
                    float(sample_width), float(sample_height),
                ):
                    detections.append({**record, "panel": None})
                if panel is not None:
                    detections.append({**record, "panel": tuple(value * inv_scale for value in panel)})

        check_process_cancelled()
        def no_corner_result() -> None:
            if successful_samples != sample_count:
                raise FacecamEvidenceIncompleteError(
                    f"Only {successful_samples}/{sample_count} facecam samples decoded; retry the source."
                )
            soe_review_miss.record_no_camera(start, end, successful_samples, review_frames)
            return None

        if successful_samples < max(4, math.ceil(sample_count * 0.5)) or not detections:
            return no_corner_result()

        clusters: list[list[dict[str, Any]]] = []
        for item in detections:
            center = (item["cx"] / width, item["cy"] / height)
            best_cluster = None
            best_distance = 1.0
            for cluster in clusters:
                panel, first_panel = item["panel"], cluster[0]["panel"]
                if (panel is None) != (first_panel is None):
                    continue
                if panel is not None and (
                    abs(panel[0] - first_panel[0]) > width * 0.035
                    or abs(panel[2] - first_panel[2]) > width * 0.035
                    or abs(panel[1] - first_panel[1]) > height * 0.12
                    or abs(panel[3] - first_panel[3]) > height * 0.12
                ):
                    continue
                cx = statistics.median(value["cx"] for value in cluster) / width
                cy = statistics.median(value["cy"] for value in cluster) / height
                distance = math.hypot(center[0] - cx, center[1] - cy)
                if distance < 0.085 and distance < best_distance:
                    best_cluster = cluster
                    best_distance = distance
            if best_cluster is None:
                clusters.append([item])
            else:
                best_cluster.append(item)

        eligible = []
        for cluster in clusters:
            indices = sorted({int(item["frame"]) for item in cluster})
            side = cluster[0]["panel"] is not None
            minimum = max(4, math.ceil(successful_samples * (0.75 if side else 0.50)))
            if len(indices) < minimum:
                continue
            if side and (
                indices[0] > 1 or indices[-1] < sample_count - 2
                or any(b - a > 3 for a, b in zip(indices, indices[1:]))
            ):
                continue
            eligible.append(cluster)
        if not eligible:
            return no_corner_result()
        def build_region(cluster: list[dict[str, Any]]) -> dict[str, Any] | None:
            hits = len({int(item["frame"]) for item in cluster})

            face_cx = statistics.median(item["cx"] for item in cluster)
            face_cy = statistics.median(item["cy"] for item in cluster)
            face_w = statistics.median(item["w"] for item in cluster)
            face_h = statistics.median(item["h"] for item in cluster)

            panel = None
            if cluster[0]["panel"] is not None:
                # Take the intersection of the observed panel, ensuring the static
                # crop never drifts over the verified seam within this candidate.
                boxes = [item["panel"] for item in cluster]
                panel = (
                    math.ceil(max(box[0] for box in boxes)),
                    math.ceil(max(box[1] for box in boxes)),
                    math.floor(min(box[2] for box in boxes)),
                    math.floor(min(box[3] for box in boxes)),
                )
                if not (
                    panel[0] <= face_cx - face_w / 2 and panel[2] >= face_cx + face_w / 2
                    and panel[1] <= face_cy - face_h / 2 and panel[3] >= face_cy + face_h / 2
                ):
                    return None

            # A 4:3 crop around the face includes the streamer's head and shoulders,
            # rather than presenting a tiny face-only zoom.
            left, top, right, bottom = panel or (0, 0, width, height)
            crop_w = int(min(right - left, width * 0.48, max(width * 0.18, face_w * 4.6)))
            crop_h = int(min(bottom - top, height * 0.48, crop_w * 0.75))
            crop_w = min(crop_w, int(crop_h * 4.0 / 3.0))
            crop_h = int(crop_w * 0.75)
            center_y = face_cy + face_h * 0.35
            x = int(max(left, min(right - crop_w, face_cx - crop_w / 2.0)))
            y = int(max(top, min(bottom - crop_h, center_y - crop_h / 2.0)))
            if panel is not None and not (
                x <= face_cx - face_w / 2 and x + crop_w >= face_cx + face_w / 2
                and y <= face_cy - face_h / 2 and y + crop_h >= face_cy + face_h / 2
            ):
                return None

            if panel is not None:
                # The upper crop stays inside the panel intersection, but
                # gameplay must avoid the union of all verified panel samples.
                excluded = (
                    math.floor(min(box[0] for box in boxes)), math.floor(min(box[1] for box in boxes)),
                    math.ceil(max(box[2] for box in boxes)), math.ceil(max(box[3] for box in boxes)),
                )
            else:
                # Corner layout has no independently traced seam. Conservatively
                # reserve the edge and the widest sampled head/shoulders area.
                # This estimates a no-gameplay region; it is not face evidence.
                far_left = math.floor(min(x, *(item["cx"] - item["w"] * 2.3 for item in cluster)))
                far_top = math.floor(min(y, *(item["cy"] - item["h"] * 1.6 for item in cluster)))
                far_right = math.ceil(max(x + crop_w, *(item["cx"] + item["w"] * 2.3 for item in cluster)))
                far_bottom = math.ceil(max(y + crop_h, *(item["cy"] + item["h"] * 2.2 for item in cluster)))
                excluded = (
                    0 if face_cx < width / 2 else max(0, far_left - math.ceil(width * .05)),
                    0 if face_cy < height / 2 else max(0, far_top - math.ceil(height * .05)),
                    width if face_cx >= width / 2 else min(width, far_right + math.ceil(width * .05)),
                    height if face_cy >= height / 2 else min(height, far_bottom + math.ceil(height * .05)),
                )

            return {
                "x": x,
                "y": y,
                "width": crop_w,
                "height": crop_h,
                "face_hits": hits,
                "sample_count": successful_samples,
                "confidence": round(hits / max(1, successful_samples), 3),
                "face_bounds": [
                    max(0, math.floor(face_cx - face_w / 2)),
                    max(0, math.floor(face_cy - face_h / 2)),
                    min(width, math.ceil(face_cx + face_w / 2)),
                    min(height, math.ceil(face_cy + face_h / 2)),
                ],
                "is_facecam": True,
                "gameplay_exclusion_bounds": list(excluded),
                "placement": "persistent_side_panel" if panel else "persistent_corner_webcam",
                **({"panel_bounds": list(panel)} if panel else {}),
            }

        for cluster in sorted(
            eligible,
            key=lambda items: (
                len({int(item["frame"]) for item in items}),
                items[0]["panel"] is not None,
                statistics.median(item["w"] * item["h"] for item in items),
            ),
            reverse=True,
        ):
            result = build_region(cluster)
            if result is not None:
                return result
        return no_corner_result()
    finally:
        capture.release()
