"""Conservative, metadata-only inventory of completed YouTube download copies."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile
import time

GRACE_DAYS = 14
DAY = 86400
MAX_BATCH = 500
AUTO_BATCH = 25
AUTO_CONSENT_VERSION = 1
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}", re.ASCII)
VIDEO_EXTENSIONS = {".mp4", ".webm", ".mkv", ".mov", ".m4v"}
SECRET = secrets.token_bytes(32)


def is_link(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def stat_identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def check_tree(path):
    """Reject symlinks and Windows junctions, including redirected parents."""
    for part in reversed((path, *path.parents)):
        info = part.lstat()
        if is_link(info) or not stat.S_ISDIR(info.st_mode) or not info.st_ino:
            raise OSError("Cache directory is redirected or unavailable.")
    return (info.st_dev, info.st_ino)


@contextmanager
def open_cache(root):
    identity = check_tree(root)
    fd = None
    try:
        if os.scandir in os.supports_fd and os.unlink in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"):
            fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            info = os.fstat(fd)
            if (info.st_dev, info.st_ino) != identity:
                raise OSError("Cache directory changed.")
        yield identity, fd
    finally:
        if fd is not None:
            os.close(fd)


def get_plan(root, archive, handle, now, limit=MAX_BATCH):
    identity, fd = handle
    total_files = total_bytes = 0
    eligible = []
    with os.scandir(fd if fd is not None else root) as listing:
        for entry in listing:
            stem, ext = os.path.splitext(entry.name)
            if not VIDEO_ID.fullmatch(stem) or ext not in VIDEO_EXTENSIONS:
                continue
            try:
                info = os.stat(entry.name, dir_fd=fd, follow_symlinks=False) if fd is not None else (root / entry.name).lstat()
            except FileNotFoundError:
                continue
            if is_link(info) or not stat.S_ISREG(info.st_mode):
                continue
            total_files += 1
            total_bytes += info.st_size
            age = (now - max(info.st_mtime, info.st_ctime)) / DAY
            if (age >= GRACE_DAYS and stem in archive and info.st_nlink == 1
                    and info.st_ino and info.st_size >= 100_000):
                eligible.append((entry.name, stat_identity(info), int(age)))
    # A bounded oldest-first batch prevents a maintenance request monopolizing scan control.
    approved = sorted(eligible, key=lambda item: (-item[2], item[0]))[:limit]
    # Age displayed is intentionally omitted from the signed data: crossing midnight
    # does not invalidate unchanged files unless it changes the exact approved batch.
    material = json.dumps([identity, [(name, key) for name, key, _ in approved]]).encode()
    token = hmac.new(SECRET, material, hashlib.sha256).hexdigest() if approved else None
    summary = {
        "total_files": total_files, "total_bytes": total_bytes,
        "eligible_files": len(approved), "eligible_bytes": sum(item[1][4] for item in approved),
        "oldest_eligible_days": approved[0][2] if approved else None,
        "grace_days": GRACE_DAYS, "plan_token": token, "blocked": False,
    }
    return summary, approved


def inventory(root: Path, archive: set[str], *, now=None, limit=MAX_BATCH):
    result = {"total_files": 0, "total_bytes": 0, "eligible_files": 0, "eligible_bytes": 0,
              "oldest_eligible_days": None, "grace_days": GRACE_DAYS, "plan_token": None, "blocked": False}
    try:
        with open_cache(root) as handle:
            result, _ = get_plan(root, archive, handle, time.time() if now is None else now, limit)
    except FileNotFoundError:
        pass
    except OSError:
        result["blocked"] = True
    return result


def clean(root: Path, archive: set[str], token: str, *, now=None, limit=MAX_BATCH):
    """Delete only confirmed, unchanged regular files. Caller must hold scan control."""
    with open_cache(root) as handle:
        identity, fd = handle
        summary, approved = get_plan(root, archive, handle, time.time() if now is None else now, limit)
        if not summary["plan_token"] or not hmac.compare_digest(summary["plan_token"], token):
            raise ValueError("The cleanup plan changed. Review storage again.")

        def check_entry(name, key):
            if check_tree(root) != identity:
                raise OSError("Cache directory changed.")
            info = (os.stat(name, dir_fd=fd, follow_symlinks=False)
                    if fd is not None else (root / name).lstat())
            if is_link(info) or stat_identity(info) != key:
                raise OSError("Cache file changed.")

        # Prevalidate all candidate files before the first unlink to avoid partial
        # removal on a stale plan. Then verify again immediately before each unlink.
        for name, key, _ in approved:
            check_entry(name, key)
        removed_files = removed_bytes = 0
        for name, key, _ in approved:
            try:
                check_entry(name, key)
                if fd is not None:
                    os.unlink(name, dir_fd=fd)
                else:
                    (root / name).unlink()
            except OSError:
                return {"ok": False, "removed_files": removed_files, "removed_bytes": removed_bytes,
                        "error": "Cleanup stopped when a cache file changed or became unavailable. Review storage again."}
            removed_files += 1
            removed_bytes += key[4]
        return {"ok": True, "removed_files": removed_files, "removed_bytes": removed_bytes}


def automatic_enabled(path: Path) -> bool:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return (isinstance(data, dict) and data.get("enabled") is True
                and type(data.get("consent_version")) is int
                and data["consent_version"] == AUTO_CONSENT_VERSION)
    except (OSError, ValueError):
        return False


def save_automatic(path: Path, enabled: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     prefix="download-cache-", suffix=".tmp", delete=False) as output:
        temporary = Path(output.name)
        try:
            json.dump({"enabled": enabled, "consent_version": AUTO_CONSENT_VERSION}, output)
            output.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
