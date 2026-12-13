from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import soe_twitch_auto_ingest as backend
from soe_autopilot import (
    DEFAULT_AUTOPILOT_SETTINGS,
    apply_autopilot,
    clearance_reason,
    load_autopilot_settings,
    normalize_autopilot_settings,
    save_autopilot_settings,
)


class AutopilotSettingsTests(unittest.TestCase):
    def test_defaults_are_off(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            settings = load_autopilot_settings(Path(folder) / "missing.json")
        self.assertFalse(settings["enabled"])
        self.assertEqual(settings, DEFAULT_AUTOPILOT_SETTINGS)

    def test_round_trip_dedupes_and_trims_names(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a" / "autopilot.json"
            saved = save_autopilot_settings(path, {
                "enabled": True, "cleared_creators": "@MyChannel, mychannel ,\nFriendTV",
            })
            self.assertEqual(saved["cleared_creators"], ["MyChannel", "FriendTV"])
            self.assertEqual(load_autopilot_settings(path), saved)

    def test_rejects_bad_types(self) -> None:
        with self.assertRaises(ValueError):
            normalize_autopilot_settings({"enabled": "yes"})
        with self.assertRaises(ValueError):
            normalize_autopilot_settings({"cleared_creators": 5})


class AutopilotClearanceTests(unittest.TestCase):
    on = {"enabled": True, "trust_local_files": True, "cleared_creators": ["MyChannel"]}

    def test_off_never_clears(self) -> None:
        self.assertEqual(clearance_reason({"source_url": ""}, {**self.on, "enabled": False}), "")

    def test_local_footage_and_cleared_channel_clear(self) -> None:
        self.assertEqual(clearance_reason({"source_url": ""}, self.on), "own_local_footage")
        self.assertEqual(clearance_reason({"source_url": "https://x", "creator": "@mychannel"}, self.on), "cleared_channel")

    def test_other_sources_wait_for_review(self) -> None:
        item = {"source_url": "https://x", "creator": "Stranger", "rights_confirmed": False, "approved_for_publish": False}
        self.assertFalse(apply_autopilot(item, self.on))
        self.assertFalse(item["rights_confirmed"])
        self.assertFalse(item["approved_for_publish"])

    def test_cleared_item_is_approved_with_reason(self) -> None:
        item = {"source_url": "https://x", "creator": "MyChannel"}
        self.assertTrue(apply_autopilot(item, self.on))
        self.assertTrue(item["rights_confirmed"])
        self.assertTrue(item["approved_for_publish"])
        self.assertEqual(item["autopilot"]["reason"], "cleared_channel")


class AutopilotQueueTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.clips = root / "clips"
        self.queue = root / "upload_queue"
        review = root / "review_data"
        review.mkdir()
        (review / "preferences.json").write_text('{"music_mode":"local"}', encoding="utf-8")
        self.settings_file = review / "autopilot_settings.json"
        output = self.clips / "src" / "finished.mp4"
        output.parent.mkdir(parents=True)
        output.write_bytes(b"video")
        (output.parent / "selected_clips.json").write_text(json.dumps([{
            "file": str(output), "creator": "MyChannel",
            "source": {"platform": "YouTube", "video_id": "v1", "url": "https://www.youtube.com/watch?v=v1", "title": "GTA moment"},
        }]), encoding="utf-8")
        self.patches = [
            patch.object(backend, "ROOT", root),
            patch.object(backend, "CLIPS_ROOT", self.clips),
            patch.object(backend, "REVIEW_DIR", review),
            patch.object(backend, "UPLOAD_QUEUE_DIR", self.queue),
            patch.object(backend, "AUTOPILOT_SETTINGS_FILE", self.settings_file),
            patch.object(backend, "set_state"),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self) -> None:
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def queued_job(self) -> dict:
        return json.loads(next(self.queue.glob("*.json")).read_text(encoding="utf-8"))

    def enqueue(self) -> int:
        return backend.enqueue_processed_outputs("YouTube", "v1", "https://www.youtube.com/watch?v=v1", "GTA moment", "MyChannel")

    def test_without_autopilot_clip_waits_for_review(self) -> None:
        self.assertEqual(self.enqueue(), 1)
        job = self.queued_job()
        self.assertFalse(job["approved_for_publish"])
        self.assertNotIn("autopilot", job)

    def test_cleared_channel_is_approved_and_sent(self) -> None:
        save_autopilot_settings(self.settings_file, {"enabled": True, "cleared_creators": ["MyChannel"]})
        with patch.object(backend, "send_autopilot_jobs_to_upload_post") as send:
            self.assertEqual(self.enqueue(), 1)
        job = self.queued_job()
        self.assertTrue(job["rights_confirmed"])
        self.assertTrue(job["approved_for_publish"])
        send.assert_called_once()


if __name__ == "__main__":
    unittest.main()
