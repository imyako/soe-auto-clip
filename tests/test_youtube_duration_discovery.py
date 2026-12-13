from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import subprocess
import unittest
from unittest.mock import patch

import soe_twitch_auto_ingest as soe


class YouTubeDurationRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.date = self.now.strftime("%Y%m%d")
        self.enterContext(patch.object(soe, "set_state"))
        self.enterContext(patch.object(soe, "STATE", {}))
        self.enterContext(patch.object(soe, "yt_dlp_command", return_value=["yt-dlp"]))
        self.enterContext(patch.object(soe, "youtube_runtime_args", return_value=[]))

    def entry(self, number, **fields):
        return {"id": f"{number:011d}", "title": "GTA VI streamer reacts to gameplay",
                "description": "Facecam reaction", "upload_date": self.date, **fields}

    def test_distinguishes_length_live_unavailable_and_documented_display_duration(self):
        rows = [
            self.entry(1), self.entry(2, duration=6), self.entry(3, duration=1800),
            self.entry(4, live_status="is_upcoming"), self.entry(5, is_live=True, duration=55),
            self.entry(6, availability="needs_auth", duration=42), self.entry(7, duration_string="1:05"),
            self.entry(8, duration=float("nan")), self.entry(9, duration_string="2:80"),
            self.entry(10, duration=56, title="GTA V streamer reacts"),
            self.entry(11, duration=57, upload_date=(self.now - timedelta(days=31)).strftime("%Y%m%d")),
        ]
        result, stats, retry = soe._eligible_youtube_metadata(rows, "reaction")
        self.assertEqual([row["duration"] for row in result], [65.0])
        self.assertEqual({k: stats[k] for k in ("too_short", "too_long", "duration_unknown",
                                              "live_or_upcoming", "unavailable_entries", "title_filtered", "stale_filtered")},
                         {"too_short": 1, "too_long": 1, "duration_unknown": 3,
                          "live_or_upcoming": 2, "unavailable_entries": 1, "title_filtered": 1, "stale_filtered": 1})
        self.assertEqual(retry, [self.entry(i)["id"] for i in (1, 8, 9)])

    def test_five_queries_fifty_unknown_recheck_only_six_same_id_and_strict_gates(self):
        entries = [self.entry(i) for i in range(1, 11)]
        search = json.dumps({"entries": entries})
        old = (self.now - timedelta(days=45)).strftime("%Y%m%d")
        full = [self.entry(1, duration=59, webpage_url="https://example.test/untrusted"),
                self.entry(2, duration=70, upload_date=old),
                self.entry(3, duration=63, title="GTA V facecam"),
                self.entry(4, duration=10000), self.entry(5, duration=45, live_status="is_live"),
                self.entry(6), self.entry(99, duration=40)]

        def call(command, timeout):
            self.assertIn("--skip-download", command)
            if "--dump-json" in command:
                self.assertEqual(timeout, 25)
                self.assertIn("--ignore-config", command)
                self.assertEqual(command[command.index("--") + 1:],
                                 [soe._canonical_youtube_url(self.entry(i)["id"]) for i in range(1, 7)])
                return subprocess.CompletedProcess(command, 0, "\n".join(map(json.dumps, full)), "")
            return subprocess.CompletedProcess(command, 0, search, "")

        with patch.object(soe, "run_cancellable", side_effect=call) as run:
            result = soe.discover_youtube_videos()
        self.assertEqual(run.call_count, 6)
        self.assertEqual([row["external_id"] for row in result], [self.entry(1)["id"]])
        self.assertEqual(result[0]["url"], soe._canonical_youtube_url(self.entry(1)["id"]))
        stats = soe.STATE["youtube_discovery_diagnostics"]
        self.assertEqual(stats["entries_seen"], 50)
        self.assertEqual(stats["duration_unknown"], 50)
        self.assertEqual(stats["duration_recheck_attempted"], 6)
        self.assertEqual(stats["duration_recheck_accepted"], 1)
        self.assertEqual(stats["fallback_queries"], 0)

    def test_five_queries_fifty_long_finds_recent_short_without_loosening_length_or_age(self):
        date_entries = [self.entry(i, duration=1800) for i in range(1, 11)]
        fallback = [self.entry(20, duration=59), self.entry(21, duration=59, title="GTA V facecam"),
                    self.entry(22, duration=59, upload_date="20220101")]

        def run(command, timeout):
            entries = fallback if command[-1].startswith("ytsearch") else date_entries
            return subprocess.CompletedProcess(command, 0, json.dumps({"entries": entries}), "")

        with patch.object(soe, "run_cancellable", side_effect=run) as call:
            result = soe.discover_youtube_videos()
        self.assertEqual(call.call_count, 6)
        self.assertEqual([row["external_id"] for row in result], [self.entry(20)["id"]])
        stats = soe.STATE["youtube_discovery_diagnostics"]
        self.assertEqual(stats["too_long"], 50)
        self.assertEqual(stats["fallback_queries"], 1)
        self.assertEqual(stats["duration_recheck_attempted"], 0)

    def test_cancel_during_metadata_recheck_propagates(self):
        completed = subprocess.CompletedProcess([], 0, json.dumps({"entries": [self.entry(1)]}), "")

        def run(command, timeout):
            if "--dump-json" in command:
                raise InterruptedError("scan stopped")
            return completed

        with patch.object(soe, "run_cancellable", side_effect=run), self.assertRaises(InterruptedError):
            soe.discover_youtube_videos()

    def test_relevance_recovers_unresolved_unknown_and_does_not_repeat_watch_check(self):
        primary = [self.entry(i) for i in range(1, 11)]
        unknown_watches = self.entry(1)
        call_order = []

        def run(command, timeout):
            if "--dump-json" in command:
                call_order.append("watch")
                self.assertNotIn("youtube:approximate_date;skip=hls,dash", command)
                self.assertIn("youtube:approximate_date", command)
                self.assertIn("--ignore-config", command)
                return subprocess.CompletedProcess(command, 0, json.dumps(unknown_watches), "")
            elif command[-1].startswith("ytsearch"):
                call_order.append("relevance")
                entries = [self.entry(90, duration=59)]
            else:
                call_order.append("weekly")
                entries = primary
            return subprocess.CompletedProcess(command, 0, json.dumps({"entries": entries}), "")

        with patch.object(soe, "run_cancellable", side_effect=run):
            found = soe.discover_youtube_videos()
        self.assertEqual(call_order, ["weekly"] * 5 + ["watch", "relevance"])
        self.assertEqual([item["external_id"] for item in found], [self.entry(90)["id"]])
        self.assertEqual(soe.STATE["youtube_discovery_diagnostics"]["duration_recheck_accepted"], 0)

    def test_explicit_rate_limit_stops_extra_discovery_requests(self):
        completed = subprocess.CompletedProcess([], 0, json.dumps({"entries": [self.entry(1)]}), "")

        def run(command, timeout):
            return subprocess.CompletedProcess(command, 1, "", "HTTP Error 429: Too Many Requests") if "--dump-json" in command else completed

        with patch.object(soe, "run_cancellable", side_effect=run) as call:
            self.assertEqual(soe.discover_youtube_videos(), [])
        self.assertEqual(call.call_count, 6)
        self.assertEqual(soe.STATE["youtube_discovery_diagnostics"]["provider_restricted"], 1)

    def test_windows_exact_partial_json_exit_zero_with_access_warning_stops_at_first_request(self):
        entries = [self.entry(i) for i in range(1, 6)]
        for reason, warning in [
            ("rate_limited", "WARNING: [youtube] HTTP Error 429: Too Many Requests"),
            ("access_verification", "WARNING: [youtube] Sign in to confirm you\ufffdre not a bot"),
            ("access_verification", "WARNING: [youtube] CAPTCHA challenge"),
        ]:
            with self.subTest(reason=reason):
                completed = subprocess.CompletedProcess([], 0, json.dumps({"entries": entries}), warning)
                with patch.object(soe, "run_cancellable", return_value=completed) as command:
                    self.assertEqual(soe.discover_youtube_videos(), [])
                command.assert_called_once()
                self.assertIn("--skip-download", command.call_args.args[0])
                self.assertNotIn("--dump-json", command.call_args.args[0])
                stats = soe.STATE["youtube_discovery_diagnostics"]
                self.assertEqual(stats["queries"], 1)
                self.assertEqual(stats["entries_seen"], 5)
                self.assertEqual(stats["duration_unknown"], 5)
                self.assertEqual(stats["duration_filtered"], 0)
                self.assertEqual(stats["provider_blocker"], reason)
                self.assertEqual(stats["duration_recheck_attempted"], 0)
                self.assertEqual(stats["fallback_queries"], 0)
                self.assertIn("stopped YouTube requests", soe.STATE["errors"][0])
                self.assertNotIn("none passed", soe.STATE["errors"][0])

    def test_access_warning_after_prior_candidate_defers_all_youtube_work(self):
        normal = subprocess.CompletedProcess([], 0, json.dumps({"entries": [self.entry(1, duration=40)]}), "")
        restricted = subprocess.CompletedProcess([], 0, json.dumps({"entries": [self.entry(2)]}),
                                                 "WARNING: [youtube] HTTP Error 429")
        with patch.object(soe, "run_cancellable", side_effect=[normal, restricted]) as command:
            self.assertEqual(soe.discover_youtube_videos(), [])
        self.assertEqual(command.call_count, 2)
        self.assertEqual(soe.STATE["youtube_discovery_diagnostics"]["provider_blocker"], "rate_limited")

    def test_scan_completion_reports_access_block_even_when_twitch_returns_zero(self):
        from pathlib import Path
        import tempfile

        dated_without_runtime = json.dumps({"entries": [self.entry(i) for i in range(1, 6)]})
        restricted = subprocess.CompletedProcess([], 0, dated_without_runtime, "HTTP Error 429: Too Many Requests")
        with (
            tempfile.TemporaryDirectory() as temporary,
            patch.object(soe, "CANCEL_FILE", Path(temporary) / "cancel"),
            patch.object(soe, "set_state", side_effect=lambda **updates: soe.STATE.update(updates)),
            patch.object(soe, "run_cancellable", return_value=restricted) as command,
            patch.object(soe, "scan_visual_ai_preflight", return_value={"ready": True}),
            patch.object(soe, "download_youtube_video") as download,
            patch.object(soe, "load_youtube_archive", return_value=set()),
            patch.object(soe, "load_twitch_clip_archive", return_value=set()),
            patch.object(soe, "load_youtube_cooldowns", return_value={}),
            patch.object(soe, "discover_twitch_clips", return_value=[]) as twitch,
            patch.object(soe, "update_youtube_reference_feed"),
            patch.object(soe, "update_reference_feed"),
            patch("soe_learning.record_scan_observations", return_value={"candidates_observed": 0,
                "features_observed": 0, "scan_count": 0}),
            patch("soe_learning.personalize_scan_candidates", side_effect=lambda values: values),
        ):
            soe.scan_and_process()
        command.assert_called_once()
        download.assert_not_called()
        twitch.assert_called_once()
        self.assertEqual(soe.STATE["status"], "complete")
        self.assertEqual(soe.STATE["processed"], 0)
        self.assertIn("YouTube rate-limited discovery", soe.STATE["message"])
        self.assertEqual(soe.STATE["youtube_discovery_diagnostics"]["provider_blocker"], "rate_limited")
        self.assertEqual(soe.STATE["youtube_discovery_diagnostics"]["queued_for_download"], 0)
