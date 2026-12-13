from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ReleasePackagingTests(unittest.TestCase):
    def test_pinned_deno_is_checksum_verified_for_windows_and_apple_silicon(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertIn('$denoVersion = "v2.9.9"', workflow)
        self.assertIn('DENO_VERSION="v2.9.9"', workflow)
        self.assertIn('DENO_ARCH="aarch64"', workflow)
        self.assertNotIn("deno-x86_64-apple-darwin", workflow)
        self.assertNotIn('DENO_ARCH="x86_64"', workflow)
        self.assertIn('deno-$DENO_ARCH-apple-darwin', workflow)
        self.assertIn("deno-x86_64-pc-windows-msvc", workflow)
        self.assertIn('efdeb5d780faba02b4af2dddaaae6b360c188f97f0e43774df56e0240b7aeade', workflow)
        self.assertIn('09a92f9c78ae8f6215631156dd5585f038aa81f9e20d185d6f8a7dcfe925e17f', workflow)
        self.assertNotIn('a9b39ef1fb1839eb3a5c37573f3967ce43be4ea0cc0592cacec7a924b2f9e6cb', workflow)
        self.assertIn('if ($expectedDenoHash -ne $actualDenoHash)', workflow)
        self.assertIn('if [ "$EXPECTED_DENO_HASH" != "$ACTUAL_DENO_HASH" ]', workflow)
        self.assertNotIn('.sha256sum', workflow)

    def test_source_dependencies_include_yt_dlp_ejs(self) -> None:
        requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn("yt-dlp[default]>=2026.12.6", requirements)

    def test_installer_and_macos_bundle_include_deno(self) -> None:
        installer = (ROOT / "installer" / "SOE.iss").read_text(encoding="utf-8")
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertIn(r'Source: "..\dist\tools\deno.exe"', installer)
        self.assertIn(r'SetupIconFile=..\dist\SOE.ico', installer)
        self.assertEqual(installer.count(r'IconFilename: "{app}\SOE.exe"'), 3)
        self.assertIn('cp "$DENO_EXTRACT/deno" "$APP_MACOS/tools/deno"', workflow)
        self.assertIn('chmod +x "$APP_MACOS/tools/yt-dlp" "$APP_MACOS/tools/deno"', workflow)

    def test_windows_ffmpeg_bundle_uses_pinned_checksum_verified_fallbacks(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertIn("function Get-VerifiedRemoteFile", workflow)
        self.assertIn("Get-FileHash $Destination -Algorithm SHA256", workflow)
        self.assertIn("Get-VerifiedRemoteFile $ffmpegSources $ffmpegZip", workflow)
        self.assertIn(
            "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/autobuild-2026-12-11-12-45/ffmpeg-N-129876-gaf226e2171-win64-gpl-shared.zip",
            workflow,
        )
        self.assertIn("ee0d8ea9fb1ba7058a5d8d775c717034d998243976d83a52868511719df5b917", workflow)
        self.assertIn(
            "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl-shared.zip",
            workflow,
        )
        self.assertIn("91089f6e9930ba877b16e65ac3363a0bcf1a28273ed3ed89eb1d71df9813da9c", workflow)
        self.assertIn(
            "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/autobuild-2026-12-10-15-30/ffmpeg-N-129786-g3166f4523b-win64-gpl-shared.zip",
            workflow,
        )
        self.assertIn("44855fa2ae10fffb4e1dc69d652c4735a0031125865725b807430e84259f2663", workflow)
        self.assertNotIn("www.gyan.dev/ffmpeg/builds", workflow)


    def test_live_stream_module_is_included_in_windows_and_macos_packages(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertEqual(workflow.count("--hidden-import soe_live_stream"), 2)
        self.assertIn("from soe_live_stream import LiveStreamError, LiveTwitchSession, normalize_twitch_channel", (ROOT / "src" / "soe_twitch_auto_ingest.py").read_text(encoding="utf-8"))

    def test_windows_release_invokes_shared_bundled_youtube_smoke(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        smoke = (ROOT / "scripts" / "youtube_discovery_smoke.py").read_text(encoding="utf-8")
        self.assertIn("python scripts/youtube_discovery_smoke.py", workflow)
        self.assertIn("--yt-dlp dist/tools/yt-dlp.exe", workflow)
        self.assertIn("--deno dist/tools/deno.exe", workflow)
        self.assertIn("def build_smoke_command", smoke)
        self.assertIn('"search_query": "GTA 6 gameplay"', smoke)
        self.assertIn('"sp": "EgIIAw=="', smoke)
        self.assertIn('"youtube:approximate_date"', smoke)
        self.assertNotIn("ytsearch3:GTA 6 gameplay", smoke)
        self.assertIn("--js-runtimes", smoke)
        self.assertIn("--skip-download", smoke)

    def test_release_stays_draft_until_all_platform_assets_are_present(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertIn('gh release create $tag', workflow)
        self.assertIn('--notes-file $notesPath', workflow)
        self.assertIn('--draft', workflow)
        self.assertIn('--target $target', workflow)
        self.assertNotIn('softprops/action-gh-release', workflow)
        self.assertIn("needs: macos-package", workflow)
        self.assertIn("gh release edit \"$CURRENT_TAG\" --repo \"$REPOSITORY\" --draft=false --latest", workflow)
        self.assertIn("SOE-Setup.exe", workflow)
        self.assertIn("SOE-macOS-arm64.zip", workflow)
        self.assertNotIn("SOE-macOS-x64.zip", workflow)
        self.assertNotIn("macos-15-intel", workflow)
        self.assertIn("Apple Silicon macOS release", workflow)

    def test_macos_release_invokes_shared_bundled_youtube_smoke(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        smoke = (ROOT / "scripts" / "youtube_discovery_smoke.py").read_text(encoding="utf-8")
        self.assertIn("python scripts/youtube_discovery_smoke.py", workflow)
        self.assertIn('--yt-dlp "$APP_MACOS/tools/yt-dlp"', workflow)
        self.assertIn('--deno "$APP_MACOS/tools/deno"', workflow)
        self.assertIn("def build_smoke_command", smoke)
        self.assertIn('"search_query": "GTA 6 gameplay"', smoke)
        self.assertIn('"sp": "EgIIAw=="', smoke)
        self.assertIn('"youtube:approximate_date"', smoke)
        self.assertNotIn("ytsearch3:GTA 6 gameplay", smoke)
        self.assertIn("--js-runtimes", smoke)
        self.assertIn("--skip-download", smoke)
        self.assertIn("no usable YouTube search entries", smoke)

    def test_macos_packaged_smoke_reports_logs_before_failing(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertIn("Smoke-test packaged SOE.app dashboard and bundled tools", workflow)
        self.assertIn("subprocess.run([str(app.resolve())], env=env, timeout=180, check=False)", workflow)
        self.assertIn("Application Support/YaKo/SOE/logs/soe.log", workflow)
        self.assertIn("if smoke_error:", workflow)
        self.assertNotIn('SOE_HEADLESS_SMOKE_TEST=1 "$APP_MACOS/SOE"', workflow)

    def test_mac_setup_documents_manual_scan_and_diagnostics(self) -> None:
        setup = (ROOT / "docs" / "MACOS_SETUP.md").read_text(encoding="utf-8")
        self.assertIn("Opening SOE does not start a scan", setup)
        self.assertIn("Test YouTube discovery", setup)
        self.assertIn("Deno", setup)

    def test_old_release_cleanup_deletes_orphaned_release_records_and_missing_tags(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertIn('release_id="$(gh api --paginate --jq ".[] | select(.tag_name == \\"$tag\\") | .id" "repos/$REPOSITORY/releases?per_page=100" | head -n 1)"', workflow)
        self.assertIn('gh api -X DELETE "repos/$REPOSITORY/releases/$release_id" >/dev/null', workflow)
        self.assertIn('echo "Removed superseded release: $tag (release ID $release_id)"', workflow)
        self.assertIn('echo "Superseded release record already absent: $tag"', workflow)
        self.assertIn('ref="repos/$REPOSITORY/git/ref/tags/$tag"', workflow)
        self.assertIn('if gh api "$ref" >/dev/null 2>&1; then', workflow)
        self.assertIn('delete_ref="repos/$REPOSITORY/git/refs/tags/$tag"', workflow)
        self.assertIn('gh api -X DELETE "$delete_ref" >/dev/null', workflow)
        self.assertNotIn('gh api -X DELETE "$ref"', workflow)
        self.assertIn('echo "Superseded tag already absent: $tag"', workflow)
        self.assertNotIn('gh release delete "$tag"', workflow)
        self.assertNotIn("--cleanup-tag", workflow)


if __name__ == "__main__":
    unittest.main()
