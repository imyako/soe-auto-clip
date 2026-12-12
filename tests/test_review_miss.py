import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch
import urllib.error
import urllib.request

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = np = None

import soe_facecam as facecam
import soe_review_miss as miss
import soe_twitch_auto_ingest as app


@unittest.skipUnless(cv2 is not None and hasattr(cv2, "CASCADE_SCALE_IMAGE"), "requires the app-pinned OpenCV 4")
class ReviewMissTests(unittest.TestCase):
    def tearDown(self):
        miss.clear()

    def sample_candidate(self, missing=False):
        capture = MagicMock()
        capture.isOpened.return_value = True
        frame = np.full((180, 320, 3), 110, dtype=np.uint8)
        actual = 0.0
        def get(prop):
            return {
                cv2.CAP_PROP_FPS: 25, cv2.CAP_PROP_FRAME_COUNT: 400,
                cv2.CAP_PROP_FRAME_WIDTH: 320, cv2.CAP_PROP_FRAME_HEIGHT: 180,
                cv2.CAP_PROP_POS_MSEC: actual,
            }[prop]
        def seek(prop, value):
            nonlocal actual
            actual = value
            return True
        capture.set.side_effect = seek
        capture.get.side_effect = get
        capture.read.side_effect = [(not missing or i != 3, frame) for i in range(16)]
        detector = MagicMock()
        detector.detectMultiScale.return_value = []
        try:
            with patch.object(cv2, "VideoCapture", return_value=capture), patch.object(facecam, "new_facecam_classifier", return_value=detector):
                result = facecam.detect_facecam_region(Path("/never/read/private-source.mp4"), start_seconds=2, end_seconds=10, allow_side_layout=True)
            self.assertIsNone(result)
            return facecam.ContentRejection.NO_VERIFIED_CORNER_FACECAM
        finally:
            self.assertEqual(capture.read.call_count, 16)  # Evidence doesn't reopen or re-read the file.

    def test_conclusive_case_records_actual_existing_frames_and_window(self):
        with patch.object(app, "cancel_requested", return_value=False):
            app.run_scanned_edit("YouTube", self.sample_candidate)
        case = miss.summary()
        self.assertEqual((case["start_seconds"], case["end_seconds"], case["checked_frames"]), (2, 10, 16))
        self.assertEqual(case["frame_times"], [3.25, 5.25, 7.25, 9.25])
        self.assertEqual(case["sample_stage"], "Facecam verification")
        self.assertNotIn("private-source", json.dumps(case))
        picture = miss.image(case["case_id"])
        self.assertLessEqual(len(picture), miss.MAX_IMAGE_BYTES)
        self.assertEqual(cv2.imdecode(np.frombuffer(picture, np.uint8), cv2.IMREAD_COLOR).shape, (216, 384, 3))
        miss.clear()
        self.assertIsNone(miss.summary())
        self.assertIsNone(miss.image(case["case_id"]))

    def test_decode_failure_cancel_and_nonrejection_do_not_create_a_case(self):
        with self.assertRaises(facecam.FacecamEvidenceIncompleteError):
            app.run_scanned_edit("YouTube", self.sample_candidate, True)
        self.assertIsNone(miss.summary())
        with patch.object(app, "cancel_requested", return_value=True):
            app.run_scanned_edit("Twitch", self.sample_candidate)
        self.assertIsNone(miss.summary())
        app.run_scanned_edit("YouTube", lambda: True)
        self.assertIsNone(miss.summary())

    def test_protected_image_and_summary_are_local_and_noncacheable(self):
        with patch.object(app, "cancel_requested", return_value=False):
            app.run_scanned_edit("YouTube", self.sample_candidate)
        case = miss.summary()
        http = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        port = http.server_address[1]
        threading.Thread(target=http.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        self.addCleanup(http.server_close); self.addCleanup(http.shutdown)
        root = f"http://127.0.0.1:{port}"
        path = "/api/review-miss/frame-sheet?case="+case["case_id"]
        with patch.object(app, "PORT", port), patch.object(app, "STATE", {"status": "processing"}):
            with urllib.request.urlopen(root+"/api/status") as response:
                self.assertEqual(json.load(response)["review_miss"]["case_id"], case["case_id"])
            foreign = urllib.request.Request(root+path, headers={"Origin": "https://example.com"})
            with self.assertRaises(urllib.error.HTTPError) as blocked:
                urllib.request.urlopen(foreign)
            self.assertEqual(blocked.exception.code, 403)
            with urllib.request.urlopen(root+path) as image:
                self.assertEqual(image.headers["Cache-Control"], "no-store")
                self.assertEqual(image.headers["Cross-Origin-Resource-Policy"], "same-origin")
                self.assertTrue(image.read().startswith(b"\xff\xd8"))
            miss.clear()
            with self.assertRaises(urllib.error.HTTPError) as gone:
                urllib.request.urlopen(root+path)
            self.assertEqual(gone.exception.code, 404)
