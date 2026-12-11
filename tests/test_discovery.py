from __future__ import annotations

import subprocess
import unittest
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

    def test_date_sort_uses_yt_dlp_date_search(self):
        completed = subprocess.CompletedProcess(['yt-dlp'], 0, '{}', '')
        with patch.object(backend, 'yt_dlp_command', return_value=['yt-dlp']), patch.object(backend, 'run_cancellable', return_value=completed) as run:
            result = backend.search_youtube('GTA 6 funny moments', sort_by='date')
        self.assertEqual(result, [])
        self.assertIn('ytsearchdate15:GTA 6 funny moments', run.call_args.args[0])

    def test_invalid_sort_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            backend.search_youtube('GTA 6 funny moments', sort_by='popular')


if __name__ == '__main__':
    unittest.main()