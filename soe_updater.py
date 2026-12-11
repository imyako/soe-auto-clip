from __future__ import annotations

"""SOE self-updater. Install only official GitHub Release ZIP assets.

Expected release assets:
  SOE-windows.zip
  SOE-windows.zip.sha256   (hex digest, optionally followed by filename)

The updater preserves user data and never replaces files in protected directories.
It should be called by the launcher before starting the application.
"""

import hashlib
import json
import os
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

OWNER = "imyako"
REPO = "soe-auto-clip"
API = f"https://api.github.com/repos/{OWNER}/{REPO}/releases/latest"
ZIP_ASSET = "SOE-windows.zip"
HASH_ASSET = ZIP_ASSET + ".sha256"
PROTECTED_DIRS = {
    "review_data", "outputs", "clips", "music", "logs", "venv",
    ".venv", "__pycache__", ".git"
}
PROTECTED_FILES = {
    "youtube_client_secret.json", "youtube_token.json", ".env",
    "twitch_token.json", "config.local.json"
}
USER_AGENT = "SOE-Updater/1.0"


class UpdateError(RuntimeError):
    pass


def _request(url: str) -> bytes:
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/vnd.github+json",
    })
    with urllib.request.urlopen(req, timeout=45) as response:
        return response.read()


def latest_release() -> dict:
    data = json.loads(_request(API))
    if data.get("draft") or data.get("prerelease"):
        raise UpdateError("Latest GitHub release is not a stable release.")
    assets = {a["name"]: a["browser_download_url"] for a in data.get("assets", [])}
    if ZIP_ASSET not in assets or HASH_ASSET not in assets:
        raise UpdateError(f"Release must include {ZIP_ASSET} and {HASH_ASSET}.")
    return {"tag": data["tag_name"], "assets": assets}


def _safe_members(zf: zipfile.ZipFile):
    for info in zf.infolist():
        name = info.filename.replace("\\", "/")
        p = PurePosixPath(name)
        if p.is_absolute() or ".." in p.parts or not p.parts:
            raise UpdateError(f"Unsafe path in update archive: {name}")
        if p.parts[0].lower() in PROTECTED_DIRS:
            continue
        if p.name.lower() in {x.lower() for x in PROTECTED_FILES}:
            continue
        if info.is_dir():
            continue
        yield info, p


def install_latest(app_dir: Path) -> str:
    app_dir = app_dir.resolve()
    release = latest_release()
    archive = _request(release["assets"][ZIP_ASSET])
    hash_text = _request(release["assets"][HASH_ASSET]).decode("ascii", "strict").strip()
    expected = hash_text.split()[0].lower()
    actual = hashlib.sha256(archive).hexdigest()
    if len(expected) != 64 or actual != expected:
        raise UpdateError("Update SHA-256 verification failed.")

    backup_root = app_dir / "update_backups" / release["tag"]
    backup_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="soe-update-") as tmp:
        tmp_path = Path(tmp)
        zip_path = tmp_path / ZIP_ASSET
        zip_path.write_bytes(archive)
        stage = tmp_path / "stage"
        stage.mkdir()
        with zipfile.ZipFile(zip_path) as zf:
            members = list(_safe_members(zf))
            for info, rel in members:
                target = (stage / Path(*rel.parts)).resolve()
                if stage.resolve() not in target.parents:
                    raise UpdateError(f"Unsafe archive path: {info.filename}")
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)

        installed = []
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
        except Exception:
            for rel in reversed(installed):
                dest = app_dir / rel
                backup = backup_root / rel
                if backup.exists():
                    shutil.copy2(backup, dest)
                else:
                    dest.unlink(missing_ok=True)
            raise
    return release["tag"]


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--app-dir", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    print(f"Installed SOE release {install_latest(args.app_dir)}")
