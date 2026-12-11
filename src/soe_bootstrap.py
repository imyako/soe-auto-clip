"""SOE startup updater. Launch this from the Start Menu shortcut."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

OWNER = "imyako"
REPO = "soe-auto-clip"
API = f"https://api.github.com/repos/{OWNER}/{REPO}/releases/latest"
SETUP_NAME = "SOE-Setup.exe"
HASH_NAME = SETUP_NAME + ".sha256"


def log(root: Path, message: str) -> None:
    try:
        folder = root / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "bootstrap.log").open("a", encoding="utf-8") as handle:
            handle.write(message.rstrip() + "\\n")
    except OSError:
        pass


def fetch(url: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "SOE-Stream-Optimization-Engine-Updater",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(request, timeout=35) as response:
        return response.read()


def update_if_needed(install_root: Path) -> None:
    release = json.loads(fetch(API).decode("utf-8"))
    if release.get("draft") or release.get("prerelease"):
        return
    tag = str(release.get("tag_name") or "")
    if not tag:
        return

    marker = install_root / "SOE-release.txt"
    installed = marker.read_text(encoding="utf-8").strip() if marker.is_file() else ""
    if installed == tag:
        return

    assets = {item.get("name"): item.get("browser_download_url") for item in release.get("assets", [])}
    if not assets.get(SETUP_NAME) or not assets.get(HASH_NAME):
        raise RuntimeError("Latest stable release is missing its installer or checksum.")

    with tempfile.TemporaryDirectory(prefix="soe-update-") as folder:
        temp = Path(folder)
        installer = temp / SETUP_NAME
        digest_file = temp / HASH_NAME
        installer.write_bytes(fetch(assets[SETUP_NAME]))
        digest_file.write_bytes(fetch(assets[HASH_NAME]))
        expected = digest_file.read_text(encoding="ascii").strip().split()[0].lower()
        actual = hashlib.sha256(installer.read_bytes()).hexdigest()
        if len(expected) != 64 or actual != expected:
            raise RuntimeError("SOE installer SHA-256 verification failed.")
        subprocess.run(
            [
                str(installer),
                "/VERYSILENT",
                "/SUPPRESSMSGBOXES",
                "/NORESTART",
                "/CLOSEAPPLICATIONS",
                f"/DIR={install_root}",
            ],
            check=True,
            timeout=600,
        )
        installed_after_update = marker.read_text(encoding="utf-8").strip() if marker.is_file() else ""
        if installed_after_update != tag:
            raise RuntimeError(
                f"Installer exited without confirming {tag} (current marker: "
                f"{installed_after_update or 'missing'}). An open SOE window may have blocked replacement."
            )


def automatic_updates_enabled(data_root: Path) -> bool:
    """Keep updates on by default, but honor a saved pause for rollback testing."""
    settings_file = data_root / "review_data" / "update_settings.json"
    try:
        settings = json.loads(settings_file.read_text(encoding="utf-8"))
        return settings.get("enabled") is not False if isinstance(settings, dict) else True
    except (OSError, json.JSONDecodeError, AttributeError):
        return True


def main() -> int:
    install_root = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    app = install_root / "SOE.exe"
    data_root = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "YaKo" / "SOE"
    if automatic_updates_enabled(data_root):
        try:
            update_if_needed(install_root)
        except Exception as exc:
            log(data_root, f"Update check failed; opening installed SOE instead: {exc}")
    else:
        log(data_root, "Automatic updates paused by the SOE update preference.")
    if not app.is_file():
        log(data_root, "SOE.exe is missing. Reinstall with SOE-Setup.exe.")
        return 1
    try:
        subprocess.Popen([str(app)], cwd=str(install_root), close_fds=True)
        return 0
    except OSError as exc:
        log(data_root, f"SOE launch failed: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
