"""A second scan moves on to Twitch clips nobody has reviewed yet."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import soe_twitch_auto_ingest as app
from soe_core import ShortReviewOutcome, report_short_review
from soe_facecam import ContentRejection


class TwitchReviewRotationTests(unittest.TestCase):
    def setUp(self):
        run = tempfile.TemporaryDirectory()
        self.addCleanup(run.cleanup)
        self.root = Path(run.name)
        self.state = dict(app.STATE)
        self.addCleanup(self.restore_state)
        self.reviewed: list[str] = []

    def restore_state(self):
        with app.LOCK:
            app.STATE.clear()
            app.STATE.update(self.state)

    def scan(self, clips, verdict):
        handed: list[str] = []

        def editor(platform, processor, target, broadcaster, clip_id, *args, **kwargs):
            handed.append(clip_id)
            return verdict(clip_id)

        def download(clip, target):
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
            patch.object(app, "load_twitch_clip_archive", return_value=set()),
            patch.object(app, "load_twitch_reviewed_clips", side_effect=lambda: list(self.reviewed)),
            patch.object(app, "save_twitch_reviewed_clips",
                         side_effect=lambda ids: self.reviewed.__setitem__(slice(None), ids)),
            patch.object(app, "download_twitch_public_clip", side_effect=download),
            patch.object(app, "run_scanned_edit", side_effect=editor),
            patch("soe_learning.record_scan_observations",
                  return_value={"candidates_observed": 0, "features_observed": 0}),
        ):
            app.scan_and_process(manual=True)
        return handed

    def test_second_scan_moves_on_to_unreviewed_clips(self):
        clips = [f"clip_{i:02d}" for i in range(20)]

        def turned_down(clip_id):
            report_short_review(ShortReviewOutcome.NO_CORROBORATING_MOUTH_MOTION)
            return ContentRejection.NO_VERIFIED_REACTION

        first = self.scan(clips, turned_down)
        second = self.scan(clips, turned_down)
        self.assertEqual(first, clips[:12])
        self.assertEqual(second, clips[12:])
        self.assertEqual(app.STATE["twitch_previously_reviewed"], 12)
        third = self.scan(clips, turned_down)
        self.assertEqual(third, [])
        self.assertTrue(any("already reviewed" in error for error in app.STATE["errors"]))

    def test_missing_facecam_verdict_also_counts_as_reviewed(self):
        self.scan(["a", "b"], lambda clip_id: ContentRejection.NO_VERIFIED_CORNER_FACECAM)
        self.assertEqual(self.reviewed, ["a", "b"])

    def test_errors_and_unfinished_reviews_are_retried(self):
        def unfinished(clip_id):
            if clip_id == "budget":
                report_short_review(ShortReviewOutcome.BUDGET_EXHAUSTED)
                return ContentRejection.NO_VERIFIED_REACTION
            if clip_id == "model_down":
                report_short_review(ShortReviewOutcome.MODEL_UNAVAILABLE)
                return False
            return False  # crash, failed render, missing tool

        clips = ["budget", "model_down", "crash"]
        self.scan(clips, unfinished)
        self.assertEqual(self.reviewed, [])
        self.assertEqual(self.scan(clips, unfinished), clips)

    def test_review_schema_change_gives_clips_a_fresh_look(self):
        with patch.object(app, "load_json", return_value={"schema": "older", "ids": ["x"]}):
            self.assertEqual(app.load_twitch_reviewed_clips(), [])
        with patch.object(app, "load_json", return_value={"schema": app.TWITCH_REVIEW_SCHEMA, "ids": ["x"]}):
            self.assertEqual(app.load_twitch_reviewed_clips(), ["x"])


if __name__ == "__main__":
    unittest.main()
