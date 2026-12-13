from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PreviewPackagingTests(unittest.TestCase):
    def test_only_trusted_opt_in_pushes_can_build_read_only_artifacts(self) -> None:
        workflow = (ROOT / ".github/workflows/preview-build.yml").read_text(encoding="utf-8")
        self.assertIn('on:\n  push:\n    branches: ["preview/soe-*"]', workflow)
        self.assertIn("permissions:\n  contents: read", workflow)
        self.assertEqual(workflow.count("github.repository == 'imyako/soe-auto-clip' && !github.event.deleted"), 2)
        self.assertEqual(workflow.count("ref: ${{ github.sha }}"), 2)
        self.assertEqual(workflow.count("persist-credentials: false"), 2)
        self.assertEqual(workflow.count("uses: actions/upload-artifact@v7"), 2)
        self.assertEqual(workflow.count("python scripts/youtube_discovery_smoke.py"), 2)
        self.assertEqual(workflow.count("SOE_HEADLESS_SMOKE_TEST"), 2)
        self.assertIn("SOE-Preview-Setup.exe.sha256", workflow)
        self.assertIn("SOE-Preview-macOS-arm64.zip.sha256", workflow)
        self.assertIn("GITHUB_SHA", workflow)
        for forbidden in ("workflow_run:", "workflow_dispatch:", "pull_request", "GH_TOKEN", "gh release", "contents: write", "Release latest"):
            self.assertNotIn(forbidden, workflow)
        stable = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        self.assertNotIn("preview/soe-", stable)
        self.assertNotIn("SOE-Preview-Setup", stable)

    def test_preview_installation_does_not_boot_the_stable_updater(self) -> None:
        installer = (ROOT / "installer/SOE.iss").read_text(encoding="utf-8")
        self.assertIn('#if GetEnv("SOE_PREVIEW") == "1"', installer)
        self.assertIn('#define MyAppExeName "SOE.exe"', installer)
        self.assertIn('#define MyAppExeName "SOE-Updater.exe"', installer)
        self.assertIn('OutputBaseFilename=SOE-Preview-Setup', installer)
        self.assertIn(r'DefaultDirName={localappdata}\Programs\YaKo\SOE Preview', installer)
        self.assertIn(r'Source: "..\dist\SOE-preview.txt"; DestDir: "{app}"', installer)
        self.assertIn("AppId={{D6BA1397-7220-4B2A-BFE7-B4BF51E3E4AB}}", installer)
        self.assertIn("AppId={{9DCA8D6B-72DB-4C1C-89BE-1B0E0C43FA71}}", installer)

    def test_packaged_preview_keeps_state_and_exports_separate(self) -> None:
        program = """
import os
import sys
from pathlib import Path
home = Path(sys.argv[1])
base = home / 'install'
base.mkdir()
(base / 'SOE-preview.txt').write_text('example-preview')
sys.executable = str(base / 'SOE.exe')
from soe_app import configure_packaged_runtime
root = configure_packaged_runtime()
from soe_paths import CLIPS_ROOT, ROOT
assert root.name == 'SOE Preview', root
assert os.environ['SOE_RUNTIME_CHANNEL'] == 'preview'
from soe_upload_post import _keyring_service
assert _keyring_service() == 'YaKo SOE Preview Upload-Post'
assert ROOT == root and CLIPS_ROOT == root / 'clips', (ROOT, CLIPS_ROOT)
assert Path(os.environ['SOE_TOOLS_DIR']) == base / 'tools'
assert not (root.parent / 'SOE').exists()
"""
        with tempfile.TemporaryDirectory() as temporary:
            env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), HOME=temporary,
                       USERPROFILE=temporary, LOCALAPPDATA=temporary, XDG_DATA_HOME=temporary)
            result = subprocess.run([sys.executable, "-c", program, temporary], env=env,
                                    text=True, capture_output=True, check=False, timeout=30)
            stderr = result.stderr
            for log in Path(temporary).rglob("soe.log"):
                stderr += log.read_text(encoding="utf-8")
            self.assertEqual(result.returncode, 0, stderr)


if __name__ == "__main__":
    unittest.main()
