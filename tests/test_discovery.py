from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import soe_twitch_auto_ingest as backend


class DiscoveryTests(unittest.TestCase):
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

    def test_date_sort_uses_yt_dlp_date_search_and_explicit_deno(self):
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
        self.assertIn('ytsearchdate15:GTA 6 funny moments', args)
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
        entries = [
            {'id': 'abcdefghijk', 'title': 'GTA 6 best chase', 'duration': 42, 'view_count': 1000},
            {'id': 'lmnopqrstuv', 'title': 'Unrelated game highlight', 'duration': 35, 'view_count': 300},
            {'id': 'not-a-video', 'title': 'GTA 6 stream', 'duration': 60},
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
