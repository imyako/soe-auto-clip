import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import soe_twitch_auto_ingest as app


class TwitchInputCountTests(unittest.TestCase):
    def setUp(self):
        run = tempfile.TemporaryDirectory()
        self.addCleanup(run.cleanup)
        self.root = Path(run.name)
        self.state = dict(app.STATE)
        self.addCleanup(self.restore_state)

    def restore_state(self):
        with app.LOCK:
            app.STATE.clear()
            app.STATE.update(self.state)

    def run_fixture(self, clips, *, cached=(), archived=(), failed=()):
        for item in cached:
            (self.root / f"Twitch_creator_{item}.mp4").write_bytes(b"a" * 80_000)
        def download(clip, target):
            if clip["id"] in failed:
                raise RuntimeError("mock download failure")
            target.write_bytes(b"b" * 88_000)
        with (
            patch.object(app, "INBOX", self.root),
            patch.object(app, "CANCEL_FILE", self.root / "cancel.flag"),
            patch.object(app, "save_json"),
            patch.object(app, "scan_visual_ai_preflight", return_value={"ready": True}),
            patch.object(app, "discover_youtube_videos", return_value=[]),
            patch.object(app, "discover_twitch_clips", return_value=[
                {"id": item, "slug": item, "broadcaster_name": "creator"} for item in clips]),
            patch.object(app, "update_reference_feed"),
            patch.object(app, "update_youtube_reference_feed"),
            patch.object(app, "load_youtube_archive", return_value=set()),
            patch.object(app, "load_twitch_clip_archive", return_value=set(archived)),
            patch.object(app, "download_twitch_public_clip", side_effect=download) as retrieve,
            patch.object(app, "run_scanned_edit", return_value=False) as editor,
            patch("soe_learning.record_scan_observations", return_value={"candidates_observed":0,"features_observed":0}),
        ):
            app.scan_and_process(manual=True)
        return retrieve, editor

    def test_twelve_local_twitch_inputs_do_not_count_as_downloads_or_exports(self):
        clips = [f"cached_{i}" for i in range(12)]
        retrieve, editor = self.run_fixture(clips, cached=clips)
        retrieve.assert_not_called()
        self.assertEqual(editor.call_count, 12)
        self.assertEqual((app.STATE["twitch_new_inputs"],app.STATE["twitch_reused_inputs"],
                          app.STATE["downloaded"],app.STATE["processed"]), (0,12,0,0))
        self.assertEqual(app.STATE["status"], "complete")

    def test_counts_reset_and_exclude_archive_and_failed_download(self):
        self.run_fixture(["old"], cached=["old"])
        retrieve, editor = self.run_fixture(["fresh","broken","archived"], archived=["archived"], failed=["broken"])
        self.assertEqual(retrieve.call_count, 2)
        self.assertEqual(editor.call_count, 1)
        self.assertEqual((app.STATE["twitch_new_inputs"],app.STATE["twitch_reused_inputs"],
                          app.STATE["downloaded"],app.STATE["processed"]), (1,0,1,0))
