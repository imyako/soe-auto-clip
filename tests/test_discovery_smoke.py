from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.youtube_discovery_smoke import build_smoke_command


class YouTubeDiscoverySmokeTests(unittest.TestCase):
    def test_packaged_smoke_uses_current_weekly_date_filter(self) -> None:
        command = build_smoke_command(Path("yt-dlp"), Path("deno"))
        search_url = command[-1]
        self.assertTrue(search_url.startswith("https://www.youtube.com/results?"))
        self.assertIn("search_query=GTA+6+gameplay", search_url)
        self.assertIn("sp=EgIIAw%3D%3D", search_url)
        self.assertIn("--extractor-args", command)
        self.assertIn("youtube:approximate_date", command)
        self.assertIn("--playlist-items", command)
        self.assertNotIn("--no-playlist", command)
        self.assertFalse(any(str(arg).startswith("ytsearchdate") for arg in command))


if __name__ == "__main__":
    unittest.main()
