from __future__ import annotations

import math
import statistics
from pathlib import Path
from typing import Any


def detect_facecam_region(
    video: Path,
    *,
    start_seconds: float = 0.0,
    end_seconds: float | None = None,
    sample_count: int = 16,
) -> dict[str, Any] | None:
    """Find a stable webcam face region for a reaction inset.

    Samples frames across the clip and looks for a face repeatedly appearing in
    the same part of the frame. One-off game character faces are less likely to
    qualify than a stationary streamer webcam. Returns source-pixel crop bounds.
    OpenCV is optional at runtime; when unavailable or no stable face is found,
    the editor keeps its normal gameplay-only layout.
    """
    try:
        import cv2
    except Exception:
        return None

    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        capture.release()
        return None

    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if fps <= 0 or frame_count <= 0:
            return None
        duration = frame_count / fps
        start = max(0.0, min(float(start_seconds), duration))
        end = duration if end_seconds is None else max(start, min(float(end_seconds), duration))
        if end - start < 2.0:
            return None

        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        if width < 160 or height < 120:
            return None

        cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        detector = cv2.CascadeClassifier(str(cascade_path))
        if detector.empty():
            return None

        times = [
            start + (end - start) * (index + 0.5) / max(1, sample_count)
            for index in range(sample_count)
        ]
        detections: list[dict[str, float]] = []
        successful_samples = 0
        scale = min(1.0, 960.0 / width)

        for frame_index, timestamp in enumerate(times):
            capture.set(cv2.CAP_PROP_POS_MSEC, timestamp * 1000.0)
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

            # Keep the largest face in each sampled frame. The persistent
            # webcam face generally wins over smaller faces in the game image.
            x, y, face_width, face_height = max(found, key=lambda item: int(item[2]) * int(item[3]))
            inv_scale = 1.0 / scale
            detections.append({
                "frame": float(frame_index),
                "cx": (float(x) + float(face_width) / 2.0) * inv_scale,
                "cy": (float(y) + float(face_height) / 2.0) * inv_scale,
                "w": float(face_width) * inv_scale,
                "h": float(face_height) * inv_scale,
            })

        if successful_samples < max(4, math.ceil(sample_count * 0.5)) or not detections:
            return None

        clusters: list[list[dict[str, float]]] = []
        for item in detections:
            center = (item["cx"] / width, item["cy"] / height)
            best_cluster = None
            best_distance = 1.0
            for cluster in clusters:
                cx = statistics.median(value["cx"] for value in cluster) / width
                cy = statistics.median(value["cy"] for value in cluster) / height
                distance = math.hypot(center[0] - cx, center[1] - cy)
                if distance < 0.13 and distance < best_distance:
                    best_cluster = cluster
                    best_distance = distance
            if best_cluster is None:
                clusters.append([item])
            else:
                best_cluster.append(item)

        cluster = max(
            clusters,
            key=lambda items: (
                len({int(item["frame"]) for item in items}),
                statistics.median(item["w"] * item["h"] for item in items),
            ),
        )
        hits = len({int(item["frame"]) for item in cluster})
        minimum_hits = max(3, math.ceil(successful_samples * 0.2))
        if hits < minimum_hits:
            return None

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
        }
    finally:
        capture.release()
