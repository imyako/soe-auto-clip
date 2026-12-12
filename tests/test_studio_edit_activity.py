from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import soe_edit_activity as activity
import soe_twitch_auto_ingest as app


class EditActivityTests(unittest.TestCase):
    def setUp(self):
        activity.begin()

    def tearDown(self):
        activity.begin()
        activity.scan_status("cancelled")

    def test_precise_worker_milestones_are_local_bounded_and_do_not_leak_source_strings(self):
        source = "Twitch clip 2/5: <script>token=C:/original/raw.mp4</script>"
        activity.scan_status("processing", f"Preparing to edit · {source}")
        activity.worker_stage(source, "Transcribing speech locally")
        activity.worker_stage(source, "Finding scene changes and candidate moments")
        activity.worker_stage(source, "Unknown debug message C:/do-not-expose.mp4")
        activity.worker_stage(source, "Sampling candidate video frames for visual review")
        activity.worker_stage(source, "Waiting for local qwen model visual review (17s elapsed)")
        activity.worker_stage(source, "Checking for a stable camera shot around the reaction")
        activity.worker_stage(source, "Rendering verified clip 1/3 with captions")
        activity.edit_outcome(source, success=True, rejected=False)
        activity.scan_status("complete", edited_sources=1)
        activity.worker_stage(source, "Rendering verified clip 1/3 with captions")
        rows = activity.snapshot()
        self.assertEqual([row["step"] for row in rows],
                         ["source","speech","candidate","visual","camera","render","edit_ready","finished"])
        self.assertEqual(rows[1]["source"], "Twitch clip 2/5")
        self.assertEqual(rows[-1]["edited_sources"], 1)
        self.assertNotIn("original", json.dumps(rows))
        self.assertNotIn("script", json.dumps(rows))
        self.assertNotIn("token", json.dumps(rows))
        activity.begin()
        for _ in range(20):
            activity.scan_status("searching")
            activity.scan_status("downloading")
        self.assertEqual(len(activity.snapshot()), activity.MAX_EVENTS)

    def test_cancel_failure_and_rejection_are_not_ready(self):
        source = "YouTube source 1/2: synthetic title"
        activity.edit_outcome(source, success=False, rejected=True)
        activity.edit_outcome(source, success=False, rejected=False)
        activity.scan_status("cancelling")
        activity.scan_status("cancelled", edited_sources=0)
        self.assertEqual([row["step"] for row in activity.snapshot()], ["skipped","no_edit","stopping","stopped"])
        self.assertEqual(activity.snapshot()[-1]["edited_sources"], 0)
        activity.begin()
        activity.scan_status("error", "Fixture log C:/unsafe/ext")
        self.assertEqual(activity.snapshot()[-1]["step"], "failed")
        self.assertNotIn("unsafe", json.dumps(activity.snapshot()))

    def test_loopback_status_includes_actual_worker_updates_not_foreign_or_cancelled_updates(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval":.01}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        host = f"http://127.0.0.1:{port}"
        def get(origin=None):
            req = urllib.request.Request(host+"/api/status", headers={"Origin":origin} if origin else {})
            with urllib.request.urlopen(req) as response:
                return json.load(response)["edit_activity"]
        with tempfile.TemporaryDirectory() as folder, patch.object(app,"PORT",port), patch.object(
            app,"STATE",{"status":"processing","cancel_requested":False}
        ),patch.object(app,"STATUS_FILE",Path(folder)/"status.json"):
            app.update_scan_processing_progress("YouTube source 1/1: ignored title", "Checking the shorter creator shot (1/3)")
            self.assertEqual(get()[0]["step"],"camera")
            self.assertEqual(get("https://example.com"),[])
            app.set_state(status="cancelling", cancel_requested=True)
            app.update_scan_processing_progress("YouTube source 1/1", "Rendering the verified clip and captions")
            self.assertEqual([row["step"] for row in get()],["camera","stopping"])
            self.assertNotIn("edit_activity",(Path(folder)/"status.json").read_text())
