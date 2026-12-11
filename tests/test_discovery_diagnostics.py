from __future__ import annotations

import unittest
from unittest.mock import patch

import soe_twitch_auto_ingest as soe


class YouTubeDiscoveryDiagnosticsTests(unittest.TestCase):
    def setUp(self) -> None:
        with soe.LOCK:
            soe.STATE["errors"] = []
            soe.STATE["youtube_discovery_diagnostics"] = {}

    def test_failed_queries_are_counted_and_explained(self) -> None:
        with patch.object(soe, "YT_DISCOVERY_QUERIES", ["query one", "query two"]), patch.object(
            soe,
            "search_youtube_with_diagnostics",
            side_effect=[
                ([], {
                    "entries_seen": 4,
                    "invalid_id": 1,
                    "duration_filtered": 2,
                    "title_filtered": 1,
                    "accepted": 0,
                    "warning": None,
                }),
                RuntimeError("YouTube challenged this network"),
            ],
        ):
            results = soe.discover_youtube_videos()

        self.assertEqual(results, [])
        with soe.LOCK:
            diagnostics = dict(soe.STATE["youtube_discovery_diagnostics"])
            errors = list(soe.STATE["errors"])
        self.assertEqual(diagnostics["queries"], 1)
        self.assertEqual(diagnostics["failed_queries"], 1)
        self.assertEqual(diagnostics["entries_seen"], 4)
        self.assertEqual(diagnostics["duration_filtered"], 2)
        self.assertTrue(any("YouTube challenged this network" in error for error in errors))
        self.assertTrue(any("none passed SOE's GTA VI" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
