from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"


class DashboardBrandingTests(unittest.TestCase):
    def test_dashboard_has_one_discovery_summary_and_metadata_test(self) -> None:
        html = (ASSETS / "twitch_auto.html").read_text(encoding="utf-8")
        scripts = re.findall(r"<script>(.*?)</script>", html, flags=re.S)
        self.assertTrue(scripts, "Dashboard must contain its application script.")
        script = "\n".join(scripts)
        self.assertEqual(script.count("const discoverySummary="), 1)
        self.assertIn('id="testYoutube"', html)
        self.assertIn('id="soeConfirmDialog"', html)
        self.assertNotIn("window.confirm(", html)
        self.assertIn("YouTube account: not connected", html)
        self.assertIn("Twitch · Public source ready", html)
        self.assertIn("Public clip sources", html)
        self.assertIn("No Twitch account", html)
        self.assertNotIn("Connect Twitch", html)
        self.assertIn("YaKo graphite studio theme", html)
        self.assertIn("A YAKO PRODUCT", html)
        self.assertNotIn("BY YAKO", html)
        self.assertIn("A YaKo product", html)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("**A YaKo product**", readme)
        self.assertNotIn("Made by YaKo", readme)
        self.assertNotIn("SOE by YaKo", readme)
        self.assertGreater(html.index('id="soe-graphite-overrides"'), html.index('id="soe-static-brand-system"'))
        self.assertIn(".review-actions{display:grid;grid-template-columns:repeat(3,minmax(0,1fr))", html)
        self.assertIn("async function testYouTubeDiscovery()", script)
        self.assertIn('"/api/diagnostics/youtube"', script)
        self.assertIn('row("JavaScript runtime (Deno)","deno")', script)
        self.assertNotIn('"\\\\n"+row("JavaScript runtime', script)

    def test_scan_is_manual_and_motion_respects_system_preferences(self) -> None:
        html = (ASSETS / "twitch_auto.html").read_text(encoding="utf-8")
        self.assertIn("Manual Scan is the default", html)
        self.assertNotRegex(html, r"(?i)<animate")
        self.assertEqual(re.findall(r"@keyframes\s+(\S+?)\s*\{", html), ["soe-scan-beacon", "soe-custom-scan-beacon"])
        self.assertIn(
            '@media(prefers-reduced-motion:reduce){.dashboard-scan-status[data-active="true"] .dashboard-phase::before{animation:none}}',
            html,
        )
        self.assertIn("@media(prefers-reduced-motion:reduce)", html)
        self.assertIn("animation:none!important", html)
        self.assertIn("var(--theme-halo)", html)
        self.assertNotRegex(html, r"(?i)<video[^>]+autoplay")
        self.assertIn("Manual scan mode", html)

    def test_readme_uses_only_existing_static_brand_assets(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        referenced = re.findall(r'src="(assets/[^"]+\.svg)"', readme)
        self.assertEqual(referenced, ["assets/soe-mark.svg", "assets/soe-studio-preview.svg"])
        for relative in referenced:
            asset = ROOT / relative
            self.assertTrue(asset.is_file(), f"Missing README artwork: {relative}")
            source = asset.read_text(encoding="utf-8")
            self.assertIn("<svg", source)
            self.assertNotRegex(source, r"(?i)<animate|<script|<foreignObject")


if __name__ == "__main__":
    unittest.main()
