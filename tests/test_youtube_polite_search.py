"""SOE asks YouTube in ways it allows: official API, spaced requests, a pause."""
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import soe_twitch_auto_ingest as app
import soe_youtube_api_search as api


def fake_service(video_ids, *, error=None):
    service = MagicMock()
    if error:
        service.search.return_value.list.return_value.execute.side_effect = error
    service.search.return_value.list.return_value.execute.return_value = {
        "items": [{"id": {"videoId": video_id}} for video_id in video_ids]}
    today = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    service.videos.return_value.list.return_value.execute.return_value = {"items": [{
        "id": video_id,
        "snippet": {"title": "GTA 6 streamer reaction facecam", "channelTitle": "Creator",
                    "publishedAt": today, "liveBroadcastContent": "none"},
        "contentDetails": {"duration": "PT1M5S"},
        "statistics": {"viewCount": "1200", "likeCount": "80", "commentCount": "9"},
    } for video_id in video_ids]}
    return service


class OfficialApiTests(unittest.TestCase):
    def test_iso_durations(self):
        self.assertEqual(api.iso_duration_seconds("PT1M5S"), 65.0)
        self.assertEqual(api.iso_duration_seconds("PT1H2S"), 3602.0)
        self.assertIsNone(api.iso_duration_seconds("garbage"))

    def test_connected_account_searches_through_the_api_not_ytdlp(self):
        with (
            patch.object(api, "connected_service", return_value=fake_service(["abcdefghijk"])),
            patch.object(app, "run_cancellable") as ytdlp,
        ):
            found, diagnostics = app.search_youtube_with_diagnostics("GTA 6 reaction", sort_by="date")
        ytdlp.assert_not_called()
        self.assertEqual(diagnostics["source"], "youtube_data_api")
        self.assertEqual([row["external_id"] for row in found], ["abcdefghijk"])
        self.assertEqual(found[0]["duration"], 65.0)

    def test_used_up_quota_stops_without_falling_back_to_scraping(self):
        service = fake_service([], error=RuntimeError("HttpError 403 quotaExceeded"))
        with (
            patch.object(api, "connected_service", return_value=service),
            patch.object(app, "run_cancellable") as ytdlp,
        ):
            found, diagnostics = app.search_youtube_with_diagnostics("GTA 6 reaction", sort_by="date")
        ytdlp.assert_not_called()
        self.assertEqual(found, [])
        self.assertEqual(diagnostics["provider_blocker"], "api_quota")

    def test_without_an_account_ytdlp_spaces_its_requests(self):
        result = SimpleNamespace(stdout='{"entries": []}', stderr="", returncode=0)
        with (
            patch.object(api, "connected_service", return_value=None),
            patch.object(app, "youtube_runtime_args", return_value=[]),
            patch.object(app, "run_cancellable", return_value=result) as ytdlp,
        ):
            app.search_youtube_with_diagnostics("GTA 6 reaction", sort_by="date")
        command = ytdlp.call_args.args[0]
        self.assertIn("--sleep-requests", command)
        self.assertGreaterEqual(int(command[command.index("--sleep-requests") + 1]), 2)
        self.assertGreater(ytdlp.call_args.kwargs["timeout"], 35)


class AccessPauseTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, app, "YT_ACCESS_PAUSED_UNTIL", app.YT_ACCESS_PAUSED_UNTIL)
        app.YT_ACCESS_PAUSED_UNTIL = None

    def test_only_youtube_checks_start_a_pause(self):
        app.pause_youtube_access("api_quota")
        self.assertIsNone(app.youtube_access_paused_until())
        app.pause_youtube_access("access_verification")
        until = app.youtube_access_paused_until()
        self.assertIsNotNone(until)
        self.assertLessEqual(until - datetime.now(timezone.utc), timedelta(hours=24))
        self.assertIsNone(app.youtube_access_paused_until(until + timedelta(seconds=1)))

    def scan(self, manual):
        with (
            patch.object(app, "CANCEL_FILE", app.ROOT / "never-cancel.flag"),
            patch.object(app, "save_json"),
            patch.object(app, "scan_visual_ai_preflight", return_value={"ready": True}),
            patch.object(app, "discover_youtube_videos", return_value=[]) as discover,
            patch.object(app, "discover_twitch_clips", return_value=[]),
            patch.object(app, "update_reference_feed"),
            patch.object(app, "update_youtube_reference_feed"),
            patch("soe_learning.record_scan_observations",
                  return_value={"candidates_observed": 0, "features_observed": 0}),
        ):
            app.scan_and_process(manual=manual)
        return discover

    def test_scheduled_scans_skip_youtube_during_a_pause_and_manual_scans_try_once(self):
        state = dict(app.STATE)
        self.addCleanup(lambda: (app.STATE.clear(), app.STATE.update(state)))
        app.pause_youtube_access("access_verification")
        self.scan(manual=False).assert_not_called()
        self.scan(manual=True).assert_called_once()


if __name__ == "__main__":
    unittest.main()
