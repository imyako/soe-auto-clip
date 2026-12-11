from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from soe_captions import caption_groups, srt_time, write_srt


class CaptionTests(unittest.TestCase):
    def test_srt_timestamp_uses_milliseconds(self):
        self.assertEqual(srt_time(62.345), '00:01:02,345')

    def test_groups_split_on_pauses_and_word_limit(self):
        words = [{'start':0.0,'end':0.2,'word':'One'},{'start':0.21,'end':0.4,'word':'two'},{'start':0.41,'end':0.6,'word':'three'},{'start':0.61,'end':0.8,'word':'four.'},{'start':1.6,'end':1.8,'word':'Again'}]
        groups = caption_groups(words, 0, 3)
        self.assertEqual(len(groups), 2)
        self.assertEqual(len(groups[0]), 4)

    def test_write_srt_exports_sidecar(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write_srt([{'start':1.0,'end':1.4,'word':'Hello'},{'start':1.4,'end':1.8,'word':'world.'}], 1.0, 3.0, Path(folder) / 'clip.srt')
            text = path.read_text(encoding='utf-8')
            self.assertIn('00:00:00,000 --> 00:00:00,800', text)
            self.assertIn('Hello world.', text)


if __name__ == '__main__':
    unittest.main()