from __future__ import annotations

import unittest

from soe_music_trends import parse_chart_html, recommend_songs


FIXTURE = """
<table>
<tr><th>Rank</th><th>Song Title</th><th>Label / Distributor</th><th>Peak</th><th>Prev</th><th>Change</th><th>Link</th></tr>
<tr>
  <td>1</td>
  <td><a href="https://open.spotify.com/track/abc">No Scrubs</a><a href="https://open.spotify.com/artist/123">TLC</a></td>
  <td>LaFace Records Sony Music Entertainment</td>
  <td>1</td><td>3</td><td>up ↑2</td><td></td>
</tr>
<tr>
  <td>2</td>
  <td><a href="https://open.spotify.com/track/xyz">MONTAGEM PHONK</a><a href="https://open.spotify.com/artist/456">DJ Example</a></td>
  <td>Independent</td>
  <td>2</td><td>2</td><td>–</td><td></td>
</tr>
</table>
"""


class ShortsMusicTrendTests(unittest.TestCase):
    def test_chart_parser_reads_rank_song_artist_and_movement(self) -> None:
        songs = parse_chart_html(FIXTURE, country="US", period="daily")
        self.assertEqual(len(songs), 2)
        self.assertEqual(songs[0]["rank"], 1)
        self.assertEqual(songs[0]["title"], "No Scrubs")
        self.assertEqual(songs[0]["artists"], "TLC")
        self.assertEqual(songs[0]["rank_change"], 2)
        self.assertIn("youtube.com/results?", songs[0]["search_url"])

    def test_recommendations_prioritize_trending_songs_and_style_cues(self) -> None:
        songs = parse_chart_html(FIXTURE)
        ranked = recommend_songs(songs, ["gta_style", "high_energy"], "GTA clutch moment", limit=2)
        self.assertEqual(ranked[0]["title"], "MONTAGEM PHONK")
        self.assertIn("style cue: phonk", ranked[0]["match_reason"])
        self.assertEqual(len(ranked), 2)
        self.assertTrue(all(item["match_reason"] for item in ranked))


if __name__ == "__main__":
    unittest.main()
