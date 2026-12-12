"""Check same-channel GitHub releases and stage an interactive Windows update."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

REPO = "imyako/soe-auto-clip"
API = f"https://api.github.com/repos/{REPO}"
PUBLIC = f"https://github.com/{REPO}/releases"
SHA = re.compile(r"[0-9a-f]{40}")
PREVIEW_TAG = re.compile(r"soe-preview-([0-9a-f]{7})")
MAX_INSTALLER_BYTES = 1024 * 1024 * 1024


class UpdateError(RuntimeError):
    pass


class OfficialRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urllib.parse.urlsplit(newurl)
        if (url.scheme != "https" or url.username or url.password or url.port not in {None, 443}
                or url.hostname not in {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}):
            raise UpdateError("An update destination was not an official GitHub asset host.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_official(url: str):
    return urllib.request.build_opener(OfficialRedirect()).open(
        urllib.request.Request(url, headers={"User-Agent": "SOE-App-Updates"}), timeout=20
    )


def bounded_chunks(response, limit: int, *, seconds: int):
    deadline = time.monotonic() + seconds
    length = response.headers.get("Content-Length")
    if length and (not length.isdigit() or int(length) > limit):
        raise UpdateError("An update response exceeded its download limit.")
    count = 0
    read = getattr(response, "read1", response.read)
    while time.monotonic() < deadline:
        chunk = read(256 * 1024)
        if not chunk:
            if length and count != int(length):
                raise UpdateError("An update download ended early.")
            return
        count += len(chunk)
        if count > limit:
            raise UpdateError("An update response exceeded its download limit.")
        yield chunk
    raise UpdateError("The update download timed out.")


def api_json(path: str):
    with open_official(API + path) as response:
        return json.loads(b"".join(bounded_chunks(response, 3 * 1024 * 1024, seconds=25)))


def read_marker(root: Path, filename: str) -> str:
    try:
        with (root / filename).open("r", encoding="utf-8-sig") as handle:
            return handle.read(160).strip()
    except (OSError, ValueError):
        return ""


def stable_version(tag: str):
    if match := re.fullmatch(r"soe-build-([0-9]{1,15})", tag):
        return ("build", int(match[1]))
    if match := re.fullmatch(r"v([0-9]{1,8})\.([0-9]{1,8})\.([0-9]{1,8})", tag):
        return ("version", *(int(n) for n in match.groups()))
    return None


@dataclass(frozen=True)
class Installed:
    channel: str
    tag: str
    sha: str = ""

    @property
    def known(self) -> bool:
        if self.channel == "preview":
            return bool(SHA.fullmatch(self.sha) and (
                self.tag == f"soe-preview-{self.sha[:7]}" or
                re.fullmatch(r"soe-preview-[0-9]{1,18}-[0-9]{1,6}", self.tag)
            ))
        return stable_version(self.tag) is not None


def read_installed(root: Path) -> Installed:
    marker = root / "SOE-preview.txt"
    tag = read_marker(root, "SOE-release.txt")
    if marker.is_file() or tag.startswith("soe-preview-"):
        return Installed("preview", tag, read_marker(root, "SOE-preview.txt"))
    return Installed("stable", tag)


@dataclass(frozen=True)
class Candidate:
    release_id: int
    channel: str
    tag: str
    sha: str
    setup_name: str

    @property
    def page(self) -> str:
        return f"{PUBLIC}/tag/{self.tag}"

    def asset(self, name: str) -> str:
        if name not in {self.setup_name, self.setup_name + ".sha256"}:
            raise UpdateError("Unknown update asset.")
        return f"{PUBLIC}/download/{self.tag}/{name}"


def candidate_from_release(release: dict, installed: Installed) -> Candidate | None:
    preview = installed.channel == "preview"
    if (release.get("draft") is not False or release.get("prerelease") is not preview
            or type(release.get("id")) is not int or release["id"] <= 0):
        return None
    tag = str(release.get("tag_name") or "")
    sha = str(release.get("target_commitish") or "")
    if preview:
        match = PREVIEW_TAG.fullmatch(tag)
        if not (match and SHA.fullmatch(sha) and sha.startswith(match[1])) or sha == installed.sha:
            return None
    else:
        before, after = stable_version(installed.tag), stable_version(tag)
        if not before or not after or before[0] != after[0] or after <= before:
            return None
    name = "SOE-Preview-Setup.exe" if preview else "SOE-Setup.exe"
    candidate = Candidate(release["id"], installed.channel, tag, sha, name)
    if not isinstance(release.get("assets"), list):
        return None
    for asset_name in (name, name + ".sha256"):
        matches = [asset for asset in release["assets"] if isinstance(asset, dict) and asset.get("name") == asset_name]
        limit = MAX_INSTALLER_BYTES if asset_name == name else 4096
        if len(matches) != 1:
            return None
        asset = matches[0]
        if (asset.get("browser_download_url") != candidate.asset(asset_name)
                or asset.get("state") != "uploaded" or type(asset.get("size")) is not int
                or not 0 < asset["size"] <= limit):
            return None
    return candidate


def check_for_update(install_root: Path) -> tuple[Installed, Candidate | None]:
    installed = read_installed(install_root)
    if not installed.known:
        return installed, None
    if installed.channel == "stable":
        return installed, candidate_from_release(api_json("/releases/latest"), installed)

    # Pick only the newest public Preview with both official Windows assets.
    # No fallback to stable or to a more easily comparable older Preview.
    releases = api_json("/releases?per_page=30")
    listed = [r for r in releases if isinstance(r, dict) and r.get("draft") is False
              and r.get("prerelease") is True and PREVIEW_TAG.fullmatch(str(r.get("tag_name") or ""))]
    if not listed:
        return installed, None
    newest = max(listed, key=lambda r: (str(r.get("published_at") or ""), str(r.get("id") or "")))
    candidate = candidate_from_release(newest, installed)
    if candidate is None:
        return installed, None
    comparison = api_json(f"/compare/{installed.sha}...{candidate.sha}?per_page=1")
    if (comparison.get("status") != "ahead" or comparison.get("behind_by") != 0
            or type(comparison.get("ahead_by")) is not int or comparison["ahead_by"] < 1):
        return installed, None
    return installed, candidate


def run_confirmed_installer(candidate: Candidate, install_root: Path, cache: Path, *, before_launch=lambda: None,
                            progress=lambda state, downloaded, total: None) -> None:
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="soe-update-", dir=cache) as folder:
        directory = Path(folder)
        progress("preparing", 0, None)
        with open_official(candidate.asset(candidate.setup_name + ".sha256")) as response:
            sidecar = b"".join(bounded_chunks(response, 4096, seconds=25)).decode("utf-8-sig").strip()
        expected = re.fullmatch(r"([0-9a-fA-F]{64})  " + re.escape(candidate.setup_name), sidecar)
        if not expected:
            raise UpdateError("The installer checksum file was invalid.")
        partial = directory / "download.part"
        digest = hashlib.sha256()
        with open_official(candidate.asset(candidate.setup_name)) as response, partial.open("xb") as file:
            length = response.headers.get("Content-Length")
            total = int(length) if length and length.isdigit() and 0 < int(length) <= MAX_INSTALLER_BYTES else None
            received = 0
            progress("downloading", received, total)
            for chunk in bounded_chunks(response, MAX_INSTALLER_BYTES, seconds=480):
                file.write(chunk)
                digest.update(chunk)
                received += len(chunk)
                progress("downloading", received, total)
        progress("verifying", received, total)
        if digest.hexdigest() != expected[1].lower():
            raise UpdateError("SOE installer SHA-256 verification failed; nothing was launched.")
        installer = directory / candidate.setup_name
        partial.replace(installer)
        before_launch()
        # Wait in the background for native confirmation. Do not force-close
        # windows or silently install if the owner cancels the wizard.
        subprocess.run(
            [str(installer), f"/DIR={install_root}", "/NORESTART", "/CLOSEAPPLICATIONS"],
            cwd=directory, check=True,
        )
        installed = read_installed(install_root)
        confirmed = (installed.channel == candidate.channel and
                     (installed.sha == candidate.sha if candidate.channel == "preview"
                      else installed.tag == candidate.tag))
        if not confirmed:
            raise UpdateError("The installer closed without confirming the requested build.")
