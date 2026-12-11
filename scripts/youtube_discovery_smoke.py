from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path
from typing import Any


BLOCKED_PATTERNS = (
    "sign in to confirm you're not a bot",
    "sign in to confirm you’re not a bot",
    "confirm you're not a bot",
    "confirm you’re not a bot",
    "http error 403",
    "http error 429",
    "too many requests",
    "rate limit",
)


def is_hosted_runner_blocked(output: str) -> bool:
    normalized = output.casefold()
    if any(pattern in normalized for pattern in BLOCKED_PATTERNS):
        return True
    # Windows console/log encoding can replace the apostrophe in "you're"
    # with U+FFFD or the literal escaped sequence. Match the stable wording
    # around it instead of depending on one exact encoding.
    return bool(
        re.search(r"sign in to confirm you.{0,48}not a bot", normalized, flags=re.DOTALL)
        or re.search(r"confirm you.{0,48}not a bot", normalized, flags=re.DOTALL)
    )


def evaluate_discovery_result(
    returncode: int,
    stdout: str,
    stderr: str,
) -> tuple[str, str]:
    """Return passed, network_limited, or failed without hiding runtime errors."""
    combined = (stderr or "") + "\n" + (stdout or "")
    if is_hosted_runner_blocked(combined):
        return (
            "network_limited",
            "YouTube challenged the hosted CI runner (anti-bot/rate-limit response). "
            "The bundled Deno and yt-dlp executables started, but live discovery could "
            "not be verified from this network. Test discovery on the target computer.",
        )

    if returncode != 0:
        detail = (stderr or stdout or "yt-dlp returned a non-zero exit code.").strip()
        return "failed", detail[-1800:]

    try:
        payload: Any = json.loads(stdout)
    except json.JSONDecodeError as exc:
        return "failed", f"yt-dlp returned invalid JSON: {exc}"

    entries = payload.get("entries", []) if isinstance(payload, dict) else []
    usable = [
        item for item in entries
        if isinstance(item, dict) and str(item.get("id") or "").strip()
    ] if isinstance(entries, list) else []
    if not usable:
        return "failed", "yt-dlp returned no usable YouTube search entries."
    return "passed", f"Live YouTube discovery returned {len(usable)} usable search entries."


def append_github_summary(message: str) -> None:
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return
    try:
        with Path(summary_path).open("a", encoding="utf-8") as handle:
            handle.write(f"### SOE YouTube discovery smoke test\n\n{message}\n\n")
    except OSError as exc:
        print(f"Could not append GitHub Actions summary: {exc}", file=sys.stderr)


def build_smoke_command(yt_dlp: Path, deno: Path) -> list[str]:
    search_url = "https://www.youtube.com/results?" + urllib.parse.urlencode({
        "search_query": "GTA 6 gameplay",
        "sp": "EgIIAw==",
    })
    return [
        str(yt_dlp),
        "--js-runtimes",
        f"deno:{deno}",
        "--skip-download",
        "--dump-single-json",
        "--quiet",
        "--no-progress",
        "--extractor-args",
        "youtube:approximate_date",
        "--playlist-items",
        "1:3",
        "--socket-timeout",
        "12",
        search_url,
    ]


def run_smoke(yt_dlp: Path, deno: Path) -> int:
    for label, executable in (("yt-dlp", yt_dlp), ("Deno", deno)):
        if not executable.is_file():
            print(f"{label} executable is missing: {executable}", file=sys.stderr)
            return 1
        if os.name != "nt" and not os.access(executable, os.X_OK):
            print(f"{label} is not executable: {executable}", file=sys.stderr)
            return 1
        try:
            version = subprocess.run(
                [str(executable), "--version"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            print(f"{label} did not start: {exc}", file=sys.stderr)
            return 1
        if version.returncode != 0:
            detail = (version.stderr or version.stdout or "").strip()
            print(f"{label} version check failed: {detail[-1000:]}", file=sys.stderr)
            return 1
        print(f"{label}: {(version.stdout or '').strip()[:120]}")

    command = build_smoke_command(yt_dlp, deno)
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"YouTube discovery smoke test could not run: {exc}", file=sys.stderr)
        return 1

    status, message = evaluate_discovery_result(
        result.returncode,
        result.stdout or "",
        result.stderr or "",
    )
    if status == "passed":
        print(f"::notice::{message}")
        append_github_summary(f"**Passed.** {message}")
        return 0
    if status == "network_limited":
        print(f"::warning::{message}")
        append_github_summary(f"**Network-limited (not verified).** {message}")
        return 0

    print(f"YouTube discovery smoke test failed: {message}", file=sys.stderr)
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check bundled yt-dlp + Deno, and classify hosted-runner anti-bot blocks."
    )
    parser.add_argument("--yt-dlp", required=True, type=Path)
    parser.add_argument("--deno", required=True, type=Path)
    args = parser.parse_args()
    return run_smoke(args.yt_dlp.expanduser(), args.deno.expanduser())


if __name__ == "__main__":
    raise SystemExit(main())
