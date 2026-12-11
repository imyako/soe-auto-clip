from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"


class GitHubBrandAssetsTests(unittest.TestCase):
    def test_static_brand_svgs_are_well_formed(self) -> None:
        for name in ("soe-mark.svg", "soe-wordmark.svg"):
            with self.subTest(name=name):
                root = ET.parse(ASSETS / name).getroot()
                self.assertTrue(root.tag.endswith("svg"))
                self.assertTrue(root.attrib.get("viewBox"))

    def test_readme_animations_are_real_compact_looping_gifs(self) -> None:
        expected = {"soe-logo-animation.gif": 3, "soe-workflow-animation.gif": 4}
        for name, frame_count in expected.items():
            with self.subTest(name=name):
                path = ASSETS / name
                data = path.read_bytes()
                self.assertTrue(data.startswith((b"GIF87a", b"GIF89a")))
                self.assertLess(len(data), 500_000)
                self.assertIn(b"NETSCAPE2.0", data)
                self.assertEqual(data.count(b"\x21\xf9\x04"), frame_count)

    def test_readme_embeds_repository_relative_animations(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("assets/soe-logo-animation.gif", readme)
        self.assertIn("assets/soe-workflow-animation.gif", readme)


if __name__ == "__main__":
    unittest.main()
