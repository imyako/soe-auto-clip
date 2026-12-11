from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import soe_twitch_auto_ingest as backend


class ShortSourcePriorityTests(unittest.TestCase):
    anchor = datetime(2026, 12, 11, tzinfo=timezone.utc)

    def pick(self, external_id, duration, age_hours=0):
        return {
            "external_id": external_id, "duration": duration,
            "published_at": (self.anchor - timedelta(hours=age_hours)).isoformat(),
            "title": "GTA 6 streamer reaction to a crazy police chase",
        }

    def test_promotes_first_ranked_short_without_removing_any_sources(self):
        queue = [self.pick("long-1", 936), self.pick("long-2", 250), self.pick("short", 65, 24)]
        result = backend.prioritize_recent_short_source(queue)
        self.assertEqual([r["external_id"] for r in result], ["short", "long-1", "long-2"])
        self.assertEqual(queue[0]["external_id"], "long-1")

    def test_does_not_promote_older_undated_or_oversize_sources(self):
        long = self.pick("long", 936)
        for short in (
            self.pick("older", 45, 25), self.pick("oversize", 65.1),
            {**self.pick("undated", 45), "published_at": None},
            self.pick("invalid", float("nan")),
        ):
            with self.subTest(short=short):
                queue = [long, short]
                self.assertIs(backend.prioritize_recent_short_source(queue), queue)

    def test_real_scan_queue_keeps_archive_and_download_limits(self):
        before = dict(backend.STATE)
        short = self.pick("short", 35)
        long = self.pick("long", 936)
        later_long = self.pick("later-long", 420)
        archived_short = self.pick("archived-short", 18)
        outside_budget_short = self.pick("outside-budget-short", 12)
        picks = [long, archived_short, short, later_long, outside_budget_short]
        attempts = []

        def download(item):
            attempts.append(item["external_id"])
            return Path(item["external_id"] + ".mp4")

        try:
            with (
                tempfile.TemporaryDirectory() as temporary,
                patch.object(backend, "scan_visual_ai_preflight", return_value={"ready": True}),
                patch.object(backend, "discover_youtube_videos", return_value=picks),
                patch.object(backend, "download_youtube_video", side_effect=download),
                patch.object(backend, "process_youtube_item", return_value=False),
                patch.object(backend, "read_editor_failure", return_value="test reaction rejection"),
                patch.object(backend, "discover_twitch_clips", return_value=[]),
                patch.object(backend, "update_reference_feed"),
                patch.object(backend, "update_youtube_reference_feed"),
                patch.object(backend, "load_youtube_archive", return_value={"archived-short"}),
                patch.object(backend, "load_twitch_clip_archive", return_value=set()),
                patch.object(backend, "save_json"),
                patch("soe_learning.record_scan_observations", side_effect=RuntimeError("test disables learning writes")),
            ):
                with patch.object(backend, "CANCEL_FILE", Path(temporary) / "cancel.flag"):
                    backend.scan_and_process()
            self.assertEqual(attempts, ["short", "long", "later-long"])
            self.assertEqual(backend.STATE["status"], "complete")
            self.assertTrue(backend.STATE["youtube_discovery_diagnostics"]["short_source_prioritized"])
        finally:
            with backend.LOCK:
                backend.STATE.clear()
                backend.STATE.update(before)
