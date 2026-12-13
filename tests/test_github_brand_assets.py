from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"


class GitHubBrandAssetsTests(unittest.TestCase):
    def test_static_brand_and_preview_svgs_are_well_formed(self) -> None:
        for name in (
            "soe-mark.svg",
            "soe-wordmark.svg",
            "soe-readme-hero.svg",
            "soe-studio-preview.svg",
            "soe-workflow.svg",
            "soe-features.svg",
            "soe-github-banner.svg",
        ):
            with self.subTest(name=name):
                root = ET.parse(ASSETS / name).getroot()
                self.assertTrue(root.tag.endswith("svg"))
                self.assertTrue(root.attrib.get("viewBox"))

    def test_readme_uses_only_static_assets(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("# SOE: Stream Optimization Engine", readme)
        self.assertIn("assets/soe-github-banner.svg", readme)
        self.assertIn("https://github.com/imyako/soe-auto-clip/releases/latest", readme)
        self.assertIn("[Browse Preview builds](https://github.com/imyako/soe-auto-clip/releases?q=soe-preview-&expanded=true)", readme)
        self.assertNotIn("img.shields.io", readme)
        self.assertNotIn(".gif", readme.lower())
        self.assertNotIn("animated", readme.lower())

    def test_dashboard_is_manual_scan_first_and_has_three_review_actions(self) -> None:
        dashboard = (ASSETS / "twitch_auto.html").read_text(encoding="utf-8")
        self.assertIn("Manual Scan is ready", dashboard)
        self.assertIn("data.enabled === true", dashboard)
        self.assertIn('class="reject"', dashboard)
        self.assertIn('class="delete"', dashboard)
        self.assertIn('class="keep"', dashboard)
        self.assertIn("deleteOutput", dashboard)


if __name__ == "__main__":
    unittest.main()
