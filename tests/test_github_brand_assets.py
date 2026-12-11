from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"


def gif_frame_count(data: bytes) -> int:
    """Count GIF image descriptors by walking the data blocks."""
    if len(data) < 13 or data[:6] not in (b"GIF87a", b"GIF89a"):
        raise AssertionError("Invalid GIF header.")
    index = 13
    packed = data[10]
    if packed & 0x80:
        index += 3 * (2 ** ((packed & 0x07) + 1))
    frames = 0
    while index < len(data):
        block = data[index]
        index += 1
        if block == 0x3B:
            return frames
        if block == 0x21:
            if index >= len(data):
                break
            index += 1  # extension label
            while index < len(data):
                length = data[index]
                index += 1
                if length == 0:
                    break
                index += length
            continue
        if block == 0x2C:
            frames += 1
            if index + 9 > len(data):
                break
            image_flags = data[index + 8]
            index += 9
            if image_flags & 0x80:
                index += 3 * (2 ** ((image_flags & 0x07) + 1))
            index += 1  # LZW minimum code size
            while index < len(data):
                length = data[index]
                index += 1
                if length == 0:
                    break
                index += length
            continue
        raise AssertionError(f"Unexpected GIF block marker: {block:#x}")
    raise AssertionError("GIF data ended before trailer.")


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
                data = (ASSETS / name).read_bytes()
                self.assertLess(len(data), 500_000)
                self.assertIn(b"NETSCAPE2.0", data)
                self.assertEqual(gif_frame_count(data), frame_count)

    def test_readme_uses_the_product_name_and_embeds_animations(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("# SOE — Stream Optimization Engine", readme)
        self.assertIn("assets/soe-logo-animation.gif", readme)
        self.assertIn("assets/soe-workflow-animation.gif", readme)


if __name__ == "__main__":
    unittest.main()
