from __future__ import annotations

"""SOE GitHub Releases updater.

Release assets must be SOE-windows.zip and SOE-windows.zip.sha256.
Run before starting the backend: py -3 soe_updater.py --check-install.
"""

import argparse
import hashlib
import json
import shutil
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

OWNER = "imyako"
REPO = "soe-auto-clip"
API = f"https://api.github.com/repos/{OWNER}/{REPO}/releases/latest"
ZIP_ASSET = "SOE-windows.zip"
HASH_ASSET = ZIP_ASSET + ".sha256"
VERSION_FILE = ".soe_installed_release"
PROTECTED_DIRS = {"review_data", "outputs", "clips", "music", "logs", "venv", ".venv", "__pycache__", ".git", "downloads", "inbox", "upload_queue", "update_backups"}
PROTECTED_FILES = {"youtube_client_secret.json", "youtube_token.json", "twitch_auth.json", "twitch_settings.json", ".env", "config.local.json"}
USER_AGENT = "SOE-Updater/1.1"


class UpdateError(RuntimeError):
    pass


def request(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=45) as response:
        return response.read()


def latest_release() -> dict:
    try:
        data = json.loads(request(API))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("No stable SOE release has been published yet.") from exc
        raise
    if data.get("draft") or data.get("prerelease"):
        raise UpdateError("Latest GitHub release is not stable.")
    assets = {a["name"]: a["browser_download_url"] for a in data.get("assets", [])}
    if ZIP_ASSET not in assets or HASH_ASSET not in assets:
        raise UpdateError(f"Release is missing {ZIP_ASSET} or {HASH_ASSET}.")
    return {"tag": data["tag_name"], "assets": assets}


def safe_members(zf: zipfile.ZipFile):
    protected_dirs = {x.lower() for x in PROTECTED_DIRS}
    protected_files = {x.lower() for x in PROTECTED_FILES}
    for info in zf.infolist():
        name = info.filename.replace("\\", "/")
        p = PurePosixPath(name)
        if p.is_absolute() or ".." in p.parts or not p.parts:
            raise UpdateError(f"Unsafe archive path: {name}")
        if p.parts[0].lower() in protected_dirs or p.name.lower() in protected_files or info.is_dir():
            continue
        yield info, p


def install_latest(app_dir: Path) -> str:
    app_dir = app_dir.resolve()
    release = latest_release()
    marker = app_dir / VERSION_FILE
    if marker.exists() and marker.read_text(encoding="utf-8").strip() == release["tag"]:
        return f"Already current: {release['tag']}"

    archive = request(release["assets"][ZIP_ASSET])
    digest_text = request(release["assets"][HASH_ASSET]).decode("ascii", "strict").strip()
    expected = digest_text.split()[0].lower()
    actual = hashlib.sha256(archive).hexdigest()
    if len(expected) != 64 or actual != expected:
        raise UpdateError("SHA-256 verification failed; update was not installed.")

    backup_root = app_dir / "update_backups" / release["tag"]
    backup_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="soe-update-") as tmp:
        tmp_path = Path(tmp)
        archive_path = tmp_path / ZIP_ASSET
        archive_path.write_bytes(archive)
        stage = tmp_path / "stage"
        stage.mkdir()
        with zipfile.ZipFile(archive_path) as zf:
            members = list(safe_members(zf))
            for info, rel in members:
                target = (stage / Path(*rel.parts)).resolve()
                if stage.resolve() not in target.parents:
                    raise UpdateError(f"Unsafe archive path: {info.filename}")
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)

        old_marker = marker.read_text(encoding="utf-8") if marker.exists() else None
        installed: list[Path] = []
        try:
            for source in stage.rglob("*"):
                if not source.is_file():
                    continue
                rel = source.relative_to(stage)
                dest = app_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists():
                    backup = backup_root / rel
                    backup.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(dest, backup)
                shutil.copy2(source, dest)
                installed.append(rel)
            marker.write_text(release["tag"], encoding="utf-8")
        except Exception:
            for rel in reversed(installed):
                dest, backup = app_dir / rel, backup_root / rel
                if backup.exists():
                    shutil.copy2(backup, dest)
                else:
                    dest.unlink(missing_ok=True)
            if old_marker is None:
                marker.unlink(missing_ok=True)
            else:
                marker.write_text(old_marker, encoding="utf-8")
            raise
    return f"Installed SOE release {release['tag']}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app-dir", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--check-install", action="store_true")
    args = parser.parse_args()
    try:
        print(install_latest(args.app_dir))
        return 0
    except UpdateError as exc:
        print(f"SOE updater: {exc}")
        return 0 if "No stable SOE release" in str(exc) else 1
    except Exception as exc:
        print(f"SOE updater failed safely: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
