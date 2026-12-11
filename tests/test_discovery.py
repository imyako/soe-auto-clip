from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import soe_twitch_auto_ingest as backend


class DiscoveryTests(unittest.TestCase):
    def test_source_filter_prioritizes_creator_reactions_not_gameplay_highlights(self):
        self.assertFalse(backend.is_reaction_source_candidate({
            "title": "GTA 6 Jason and Lucia are a couple",
            "description": "A story scene showing the new update.",
        }))
        self.assertFalse(backend.is_reaction_source_candidate({
            "title": "GTA 6 Just Got a New Update",
            "description": "New story and gameplay footage.",
        }))
        self.assertFalse(backend.is_reaction_source_candidate({
            "title": "GTA 6 best gameplay moments",
            "description": "A wild police chase and unexpected crash.",
        }))
        self.assertTrue(backend.is_reaction_source_candidate({
            "title": "GTA 6 streamer reaction to a crazy police chase",
            "description": "Live facecam reaction.",
        }))

    def test_query_hits_merge_and_track_coverage(self):
        index = {}
        one = {'id':'youtube:abcdefghijk','title':'GTA 6 funny moment','trend_score':60,'views':1000}
        two = {'id':'youtube:abcdefghijk','title':'GTA 6 funny moment','trend_score':61,'views':1200}
        backend.merge_discovery_result(index, one, 'GTA 6 funny moments')
        backend.merge_discovery_result(index, two, 'GTA 6 recent gameplay')
        item = index['youtube:abcdefghijk']
        self.assertEqual(item['query_coverage'], 2)
        self.assertEqual(len(item['matched_queries']), 2)
        self.assertGreater(item['trend_score'], item['raw_trend_score'])
        self.assertEqual(item['views'], 1200)

    def test_date_sort_uses_supported_search_extractor_and_explicit_deno(self):
        completed = subprocess.CompletedProcess(['yt-dlp'], 0, '{}', '')
        with (
            patch.object(backend, 'yt_dlp_command', return_value=['yt-dlp']),
            patch.object(backend, 'youtube_runtime_args', return_value=['--js-runtimes', 'deno:/app/tools/deno']),
            patch.object(backend, 'run_cancellable', return_value=completed) as run,
        ):
            result = backend.search_youtube('GTA 6 funny moments', sort_by='date')
        self.assertEqual(result, [])
        args = run.call_args.args[0]
        self.assertIn('--js-runtimes', args)
        self.assertIn('deno:/app/tools/deno', args)
        search_url = next(str(arg) for arg in args if str(arg).startswith("https://www.youtube.com/results?"))
        self.assertIn("search_query=GTA+6+funny+moments", search_url)
        self.assertIn("sp=EgIIAw%3D%3D", search_url)
        self.assertIn("--playlist-items", args)
        self.assertIn(f"1:{backend.YT_RESULTS_PER_QUERY}", args)
        self.assertIn("--extractor-args", args)
        self.assertIn("youtube:approximate_date;skip=hls,dash", args)
        self.assertIn("--ignore-no-formats-error", args)
        self.assertNotIn("--flat-playlist", args)
        self.assertFalse(any(str(arg).startswith("ytsearchdate") for arg in args))
        self.assertNotIn('--ignore-errors', args)
        self.assertNotIn('--no-warnings', args)

    def test_invalid_sort_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            backend.search_youtube('GTA 6 funny moments', sort_by='popular')

    def test_missing_deno_is_an_explicit_error(self):
        with tempfile.TemporaryDirectory() as folder:
            with (
                patch.object(backend, 'TOOLS_ROOT', Path(folder)),
                patch.object(backend.shutil, 'which', return_value=None),
            ):
                with self.assertRaisesRegex(RuntimeError, 'Deno JavaScript runtime'):
                    backend.youtube_runtime_args()

    def test_youtube_extractor_failures_are_not_silently_ignored(self):
        failed = subprocess.CompletedProcess(
            ['yt-dlp'], 1, '', '[youtube:search] JavaScript challenge solver failed'
        )
        with (
            patch.object(backend, 'yt_dlp_command', return_value=['yt-dlp']),
            patch.object(backend, 'youtube_runtime_args', return_value=['--js-runtimes', 'deno:/app/tools/deno']),
            patch.object(backend, 'run_cancellable', return_value=failed),
        ):
            with self.assertRaisesRegex(RuntimeError, 'challenge solver failed'):
                backend.search_youtube('GTA 6 funny moments')

    def test_search_diagnostics_identify_filtered_non_gta_results(self):
        recent_date = datetime.now(timezone.utc).strftime("%Y%m%d")
        entries = [
            {'id': 'abcdefghijk', 'title': 'GTA 6 best chase', 'duration': 42, 'view_count': 1000, 'upload_date': recent_date},
            {'id': 'lmnopqrstuv', 'title': 'Unrelated game highlight', 'duration': 35, 'view_count': 300, 'upload_date': recent_date},
            {'id': 'not-video', 'title': 'GTA 6 stream', 'duration': 60},
        ]
        completed = subprocess.CompletedProcess(
            ['yt-dlp'], 0, json.dumps({'entries': entries}), ''
        )
        with (
            patch.object(backend, 'yt_dlp_command', return_value=['yt-dlp']),
            patch.object(backend, 'youtube_runtime_args', return_value=['--js-runtimes', 'deno:/app/tools/deno']),
            patch.object(backend, 'run_cancellable', return_value=completed),
        ):
            results, diagnostics = backend.search_youtube_with_diagnostics('GTA 6 best chase')
        self.assertEqual(len(results), 1)
        self.assertEqual(diagnostics['entries_seen'], 3)
        self.assertEqual(diagnostics['title_filtered'], 1)
        self.assertEqual(diagnostics['invalid_id'], 1)
        self.assertEqual(diagnostics['accepted'], 1)
        self.assertEqual(diagnostics['stale_filtered'], 0)
        self.assertEqual(diagnostics['missing_date_filtered'], 0)

    def test_date_sorted_manual_search_ranks_newer_uploads_first(self):
        today = datetime.now(timezone.utc).strftime("%Y%m%d")
        yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y%m%d")
        entries = [
            {"id": "oldvideo123", "title": "GTA 6 older chase", "duration": 40, "upload_date": yesterday, "view_count": 50000},
            {"id": "newvideo123", "title": "GTA 6 newest chase", "duration": 42, "upload_date": today, "view_count": 500},
        ]
        completed = subprocess.CompletedProcess(["yt-dlp"], 0, json.dumps({"entries": entries}), "")
        with (
            patch.object(backend, "yt_dlp_command", return_value=["yt-dlp"]),
            patch.object(backend, "youtube_runtime_args", return_value=["--js-runtimes", "deno:/app/tools/deno"]),
            patch.object(backend, "run_cancellable", return_value=completed),
        ):
            results = backend.search_youtube("GTA 6 chase", sort_by="date")
        self.assertEqual(
            [item["external_id"] for item in results],
            ["newvideo123", "oldvideo123"],
        )

    def test_search_excludes_uploads_older_than_thirty_days_and_missing_dates(self):
        recent_date = datetime.now(timezone.utc).strftime("%Y%m%d")
        stale_date = (datetime.now(timezone.utc) - timedelta(days=45)).strftime("%Y%m%d")
        entries = [
            {"id": "abcdefghijk", "title": "GTA 6 new gameplay moment", "duration": 42, "view_count": 1000, "upload_date": recent_date},
            {"id": "lmnopqrstuv", "title": "GTA 6 old gameplay moment", "duration": 35, "view_count": 90000, "upload_date": stale_date},
            {"id": "zyxwvutsrqp", "title": "GTA 6 undated gameplay moment", "duration": 35, "view_count": 5000},
        ]
        completed = subprocess.CompletedProcess(["yt-dlp"], 0, json.dumps({"entries": entries}), "")
        with (
            patch.object(backend, "yt_dlp_command", return_value=["yt-dlp"]),
            patch.object(backend, "youtube_runtime_args", return_value=["--js-runtimes", "deno:/app/tools/deno"]),
            patch.object(backend, "run_cancellable", return_value=completed),
        ):
            results, diagnostics = backend.search_youtube_with_diagnostics("GTA 6 gameplay", sort_by="date")
        self.assertEqual([item["external_id"] for item in results], ["abcdefghijk"])
        self.assertEqual(diagnostics["stale_filtered"], 1)
        self.assertEqual(diagnostics["missing_date_filtered"], 1)

    def test_metadata_only_playlist_retains_fresh_reaction_candidates_without_formats(self):
        now = datetime.now(timezone.utc)
        today = now.strftime("%Y%m%d")
        yesterday = (now - timedelta(days=1)).strftime("%Y%m%d")
        stale = (now - timedelta(days=45)).strftime("%Y%m%d")
        entries = [
            {"id": "oldvideo123", "title": "GTA 6 streamer reaction", "duration": 40, "upload_date": stale},
            {"id": "secondvid12", "title": "GTA 6 streamer reacts", "duration": 38,
             "upload_date": yesterday, "formats": [], "description": "Creator B facecam", "channel": "Creator B"},
            {"id": "newvideo123", "title": "GTA 6 streamer's reaction", "duration": 42,
             "upload_date": today, "formats": [], "description": "Creator A facecam", "channel": "Creator A"},
            {"id": "nodatevid12", "title": "GTA 6 streamer reaction", "duration": 36, "formats": []},
        ]
        completed = subprocess.CompletedProcess(["yt-dlp"], 0, json.dumps({"entries": entries}), "")
        with (
            patch.object(backend, "yt_dlp_command", return_value=["yt-dlp"]),
            patch.object(backend, "youtube_runtime_args", return_value=["--js-runtimes", "deno:/app/tools/deno"]),
            patch.object(backend, "run_cancellable", return_value=completed),
        ):
            results, diagnostics = backend.search_youtube_with_diagnostics("GTA 6 streamers", sort_by="date")
        self.assertEqual([item["external_id"] for item in results], ["newvideo123", "secondvid12"])
        self.assertEqual([item["creator"] for item in results], ["Creator A", "Creator B"])
        self.assertTrue(all(backend.is_reaction_source_candidate(item) for item in results))
        self.assertEqual(diagnostics["stale_filtered"], 1)
        self.assertEqual(diagnostics["missing_date_filtered"], 1)

    def test_cancelled_query_stops_discovery_before_next_search(self):
        with (
            patch.object(backend, "YT_DISCOVERY_QUERIES", ["first recent query", "second recent query"]),
            patch.object(backend, "search_youtube_with_diagnostics", side_effect=InterruptedError("Scan cancelled by user.")) as search,
            patch.object(backend, "set_state"),
        ):
            with self.assertRaisesRegex(InterruptedError, "cancelled"):
                backend.discover_youtube_videos()
        self.assertEqual(search.call_count, 1)

    def test_discovery_ranks_newest_recent_video_before_higher_score_older_video(self):
        now = datetime.now(timezone.utc)
        newer_date = now.strftime("%Y-%m-%dT%H:%M:%S+00:00")
        older_date = (now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
        previous_state = dict(backend.STATE)
        candidates = [
            {
                "id": "youtube:oldvideo12345", "external_id": "oldvideo12345",
                "title": "GTA 6 streamer reaction funny moment", "creator": "Creator A",
                "published_at": older_date, "trend_score": 99, "views_per_hour": 5000,
                "views": 100000,
            },
            {
                "id": "youtube:newvideo12345", "external_id": "newvideo12345",
                "title": "GTA 6 latest streamer reaction chase", "creator": "Creator B",
                "published_at": newer_date, "trend_score": 40, "views_per_hour": 100,
                "views": 1000,
            },
        ]
        diagnostics = {
            "entries_seen": 2, "invalid_id": 0, "duration_filtered": 0,
            "title_filtered": 0, "stale_filtered": 0,
            "missing_date_filtered": 0, "accepted": 2, "warning": None,
        }
        try:
            backend.STATE["errors"] = []
            with (
                patch.object(backend, "YT_DISCOVERY_QUERIES", ["one recent query"]),
                patch.object(backend, "search_youtube_with_diagnostics", return_value=(candidates, diagnostics)),
                patch.object(backend, "set_state"),
            ):
                result = backend.discover_youtube_videos()
            self.assertEqual(
                [item["external_id"] for item in result],
                ["newvideo12345", "oldvideo12345"],
            )
        finally:
            backend.STATE.clear()
            backend.STATE.update(previous_state)

    def test_all_empty_searches_leave_a_visible_diagnostic(self):
        prior = dict(backend.STATE)
        empty = {
            'entries_seen': 0, 'invalid_id': 0, 'duration_filtered': 0,
            'title_filtered': 0, 'accepted': 0, 'warning': None,
        }
        try:
            backend.STATE['errors'] = []
            with (
                patch.object(backend, 'search_youtube_with_diagnostics', return_value=([], empty)),
                patch.object(backend, 'set_state'),
            ):
                self.assertEqual(backend.discover_youtube_videos(), [])
            self.assertEqual(backend.STATE['youtube_discovery_diagnostics']['queries'], len(backend.YT_DISCOVERY_QUERIES))
            self.assertTrue(any('returned no search entries' in error for error in backend.STATE['errors']))
        finally:
            backend.STATE.clear()
            backend.STATE.update(prior)


if __name__ == '__main__':
    unittest.main()
