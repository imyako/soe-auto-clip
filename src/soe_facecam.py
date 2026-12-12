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


def detect_facecam_region(
    video: Path,
    *,
    start_seconds: float = 0.0,
    end_seconds: float | None = None,
    sample_count: int = 16,
) -> dict[str, Any] | None:
    """Find a persistent corner webcam overlay, not a face anywhere in gameplay.

    A face must be small, repeatedly visible in the same screen corner, and
    present in at least half the sampled frames. This deliberately rejects
    centered cutscene characters and ordinary full-screen story footage.
    Return crop bounds or None after complete sampling finds no corner camera.
    A read/metadata problem is not a conclusive content verdict.
    """
    if sample_count < 4:
        raise ValueError("Facecam verification requires at least four samples.")
    check_process_cancelled()
    detector = new_facecam_classifier()
    import cv2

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
        detections: list[dict[str, float]] = []
        successful_samples = 0
        scale = min(1.0, 960.0 / width)

        for frame_index, timestamp in enumerate(times):
            check_process_cancelled()
            if not capture.set(cv2.CAP_PROP_POS_MSEC, timestamp * 1000.0):
                continue
            ok, frame = capture.read()
            if not ok or frame is None:
                continue
            successful_samples += 1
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
                if not is_corner_facecam_detection(
                    float(x), float(y), float(face_width), float(face_height),
                    float(sample_width), float(sample_height),
                ):
                    continue
                detections.append({
                    "frame": float(frame_index),
                    "cx": (float(x) + float(face_width) / 2.0) * inv_scale,
                    "cy": (float(y) + float(face_height) / 2.0) * inv_scale,
                    "w": float(face_width) * inv_scale,
                    "h": float(face_height) * inv_scale,
                })

        check_process_cancelled()
        def no_corner_result() -> None:
            if successful_samples != sample_count:
                raise FacecamEvidenceIncompleteError(
                    f"Only {successful_samples}/{sample_count} facecam samples decoded; retry the source."
                )
            return None

        if successful_samples < max(4, math.ceil(sample_count * 0.5)) or not detections:
            return no_corner_result()

        clusters: list[list[dict[str, float]]] = []
        for item in detections:
            center = (item["cx"] / width, item["cy"] / height)
            best_cluster = None
            best_distance = 1.0
            for cluster in clusters:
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

        # Prefer a face that persists at a stable screen location across
        # sampled moments, rather than the largest face in one gameplay frame.
        cluster = max(
            clusters,
            key=lambda items: (
                len({int(item["frame"]) for item in items}),
                statistics.median(item["w"] * item["h"] for item in items),
            ),
        )
        hits = len({int(item["frame"]) for item in cluster})
        minimum_hits = max(4, math.ceil(successful_samples * 0.50))
        if hits < minimum_hits:
            return no_corner_result()

        face_cx = statistics.median(item["cx"] for item in cluster)
        face_cy = statistics.median(item["cy"] for item in cluster)
        face_w = statistics.median(item["w"] for item in cluster)
        face_h = statistics.median(item["h"] for item in cluster)

        # A 4:3 crop around the face includes the streamer's head and shoulders,
        # rather than presenting a tiny face-only zoom.
        crop_w = int(min(width * 0.48, max(width * 0.18, face_w * 4.6)))
        crop_h = int(min(height * 0.48, crop_w * 0.75))
        crop_w = min(crop_w, int(crop_h * 4.0 / 3.0))
        crop_h = int(crop_w * 0.75)
        center_y = face_cy + face_h * 0.35
        x = int(max(0, min(width - crop_w, face_cx - crop_w / 2.0)))
        y = int(max(0, min(height - crop_h, center_y - crop_h / 2.0)))

        return {
            "x": x,
            "y": y,
            "width": crop_w,
            "height": crop_h,
            "face_hits": hits,
            "sample_count": successful_samples,
            "confidence": round(hits / max(1, successful_samples), 3),
            "is_facecam": True,
            "placement": "persistent_corner_webcam",
        }
    finally:
        capture.release()
