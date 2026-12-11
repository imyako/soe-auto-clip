from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ReleasePackagingTests(unittest.TestCase):
    def test_pinned_deno_is_checksum_verified_for_both_platforms(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertIn('$denoVersion = "v2.9.9"', workflow)
        self.assertIn('DENO_VERSION="v2.9.9"', workflow)
        self.assertIn("DENO_ARCH=\"aarch64\"", workflow)
        self.assertIn('deno-$DENO_ARCH-apple-darwin', workflow)
        self.assertIn("deno-x86_64-pc-windows-msvc", workflow)
        self.assertIn("DENO_HASH", workflow)
        self.assertIn("expectedDenoHash", workflow)
        self.assertIn("test \"$EXPECTED_DENO_HASH\" = \"$ACTUAL_DENO_HASH\"", workflow)

    def test_installer_and_macos_bundle_include_deno(self) -> None:
        installer = (ROOT / "installer" / "SOE.iss").read_text(encoding="utf-8")
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertIn('Source: "..\\\\dist\\\\tools\\\\deno.exe"', installer)
        self.assertIn('cp "$DENO_EXTRACT/deno" "$APP_MACOS/tools/deno"', workflow)
        self.assertIn('chmod +x "$APP_MACOS/tools/yt-dlp" "$APP_MACOS/tools/deno"', workflow)

    def test_mac_setup_documents_manual_scan_and_diagnostics(self) -> None:
        setup = (ROOT / "docs" / "MACOS_SETUP.md").read_text(encoding="utf-8")
        self.assertIn("Opening SOE does not start a scan", setup)
        self.assertIn("Test YouTube discovery", setup)
        self.assertIn("Deno", setup)


if __name__ == "__main__":
    unittest.main()
