<div align="center">

<img src="assets/soe-mark.svg" alt="SOE mark" width="112" />

# SOE Auto-Clip

<sub>**A YaKo product · Made by YaKo**</sub>

**Discover the moment. Shape the story. Learn what works.**

A Windows-first, local-first AI clipping workspace for gaming creators — starting with GTA.

[![CI](https://github.com/imyako/soe-auto-clip/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/imyako/soe-auto-clip/actions/workflows/ci.yml)
[![Latest Release](https://img.shields.io/github/v/release/imyako/soe-auto-clip?display_name=tag&label=stable%20build)](https://github.com/imyako/soe-auto-clip/releases/latest)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Windows-0078D4?logo=windows&logoColor=white)](#windows-installation)

[**Install SOE**](https://raw.githubusercontent.com/imyako/soe-auto-clip/main/INSTALL_SOE.bat) · [**Latest Release**](https://github.com/imyako/soe-auto-clip/releases/latest) · [**Documentation**](docs/)

</div>

---

## ✦ What is SOE?

SOE is a local-first clip discovery and editing application. It scouts public GTA videos, analyzes candidate moments, creates vertical edits, and gives the creator tools to review the results. Its long-term direction is an adaptive clipping assistant that learns from creator feedback and the performance of the creator's own channel.

**The goal is not to flood a channel with clips. The goal is to find the moments worth watching, edit them clearly, and improve the process with evidence.**

## Product areas

| Area | What it does |
| --- | --- |
| **Automatic scouting** | Starts shortly after launch, then repeats on a saved 1–24 hour cadence while the desktop app is open. |\n| **Discovery** | Searches configured GTA creator/highlight queries and ranks public candidates by freshness and view momentum. |
| **Moment analysis** | Combines transcript, pacing, scene changes, and audio-event evidence to identify candidate moments. |
| **Vertical editing** | Builds short-form edits with captions and a mobile-first frame. |
| **GTA learning** | Stores local keep/reject feedback and applies small, explainable preference adjustments to future rankings. |
| **Shorts music research** | Reads public YouTube Shorts chart data and recommends tracks by clip style. The licensed track is selected in YouTube's Shorts Audio Picker. |
| **Publishing** | Supports user-authorized YouTube uploads through the official Data API when the selected music workflow permits it. |
| **Local dashboard** | Brings scouting status, outputs, music recommendations, publishing settings, and learning feedback together. |
| **Safe updates** | Installs verified GitHub Releases while preserving user data and credentials. |

## ✧ How it works

```text
Public GTA sources
       │
       ▼
Discovery & source ranking
       │
       ▼
Local analysis ── transcript · audio · scene changes
       │
       ▼
Candidate moments ── score · timestamps · reasons
       │
       ▼
Vertical editor ── crop · captions · sound · export checks
       │
       ▼
Creator review ── keep / reject / revise
       │
       ▼
Local GTA learning profile
       │
       └──────────── improves future candidate ranking
```

Audience-performance learning is a separate milestone: SOE must connect the creator's authorized YouTube Analytics data and reliably match metrics to individual outputs before using those metrics as training evidence.

## Windows installation

### One-file installer

1. Install **Python 3.11 or newer**.
2. Install **FFmpeg** and make sure both `ffmpeg` and `ffprobe` are available on PATH.
3. Download and run **[INSTALL_SOE.bat](https://raw.githubusercontent.com/imyako/soe-auto-clip/main/INSTALL_SOE.bat)**.
4. The installer downloads the latest stable Windows package, verifies its SHA-256 checksum, installs under your user profile, and creates a Start Menu shortcut.
5. Launch SOE. The first run creates an isolated `.venv` and installs Python dependencies.

No administrator rights are normally required. An internet connection is required for the first setup and updates.

### Run from a source checkout

```powershell
py -3 soe_setup.py
.\START_SOE.bat
```

## Dashboard setup

### Automatic scouting
SOE starts its first discovery and editing run shortly after launch. By default, it repeats every **6 hours** while the desktop app is open. The dashboard lets you pause/resume future scheduled runs and choose a 1, 3, 6, 12, or 24-hour cadence. Pausing automation does not interrupt an export already in progress; manual scans remain available.

### YouTube discovery
SOE's public YouTube discovery does not require connecting a YouTube account. It does not use browser cookies or bypass private, age-gated, DRM-protected, or sign-in-only sources. Only process sources you have permission to use.

### Google / YouTube publishing
1. Open [Google Cloud Credentials](https://console.cloud.google.com/apis/credentials).
2. Select or create a project and enable **YouTube Data API v3**.
3. Create an OAuth Client ID with application type **Desktop app**.
4. Download the JSON file.
5. In SOE, select the file and choose **Import file & connect Google**.

SOE validates and stores the credential locally, then starts Google sign-in. Google still requires the one-time project and client creation. New uploads default to **Private**.

### Shorts music
SOE can discover charting songs and recommend matches, but the official Shorts catalog is not exposed as a track-selection feature in the YouTube upload API. In **Official YouTube Shorts music** mode, SOE leaves the song out of the rendered file and holds API uploads so the creator can add the licensed song through YouTube's Shorts Audio Picker. Track availability and permitted duration vary. Local or original music modes have different upload behavior; only use music you own or are licensed to use.

## The learning system

SOE starts with **GTA-only preference learning**. The local learner records creator feedback and makes bounded ranking adjustments for clip styles. It is not currently retraining the underlying language or vision model.

The next learning milestone is creator-authorized YouTube Analytics integration. The intended signals include engaged views, stayed-to-watch, average view duration, average percentage viewed, likes, shares, comments, and subscribers gained — only when the platform exposes the metric for the authorized channel. Missing metrics must remain missing, not be treated as zero.

See [SOE Clipping Skill](SOE_CLIPPING_SKILL.md) and [Learning Roadmap](docs/ROADMAP.md).

## Project layout

```text
soe-auto-clip/
├── .github/                 # CI, releases, issue forms, Dependabot
├── assets/                  # Repository branding
├── docs/                    # Architecture, development, roadmap
├── tests/                   # Automated tests
├── CHANGELOG.md
├── CONTRIBUTING.md
├── SECURITY.md
├── soe_twitch_auto_ingest.py
├── soe_clip_factory.py
├── soe_learning.py
├── soe_automation.py
├── soe_music_trends.py
├── soe_youtube_uploader.py
├── soe_setup.py
├── soe_updater.py
├── twitch_auto.html
├── requirements.txt
├── START_SOE.bat
├── INSTALL_SOE.bat
└── INSTALL_SOE.ps1
```

The main runtime scripts remain at the repository root because the Windows launcher, updater, and release package currently expect those paths. Documentation, tests, assets, and automation are grouped into dedicated folders.

## Development & quality checks

```powershell
py -3 -m pip install -r requirements.txt
py -3 -m unittest discover -s tests -v
```

GitHub Actions checks Python compilation, runs the test suite, validates dashboard JavaScript, compiles Windows runtime files, parses the PowerShell installer, and builds/verifies the Windows update archive. Successful main-branch CI runs trigger a rolling stable release.

Before calling a build production-ready, still perform an end-to-end test on a real Windows machine: first launch, FFmpeg detection, a permitted source download, a successful rendered clip, OAuth sign-in, and the Shorts Audio Picker handoff.

## Privacy & local data

SOE stores its working preferences, learning profile, tokens, queues, downloaded media, and rendered clips locally. Do not commit `review_data/`, `.env`, OAuth JSON, tokens, private media, music files, or generated outputs. The repository's `.gitignore` excludes the main local-data locations.

## Documentation

- [Architecture & data flow](docs/ARCHITECTURE.md)
- [Development guide](docs/DEVELOPMENT.md)
- [Product and engineering roadmap](docs/ROADMAP.md)
- [GTA clipping skill](SOE_CLIPPING_SKILL.md)

## Contribution & project health

- [Contributing guide](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Changelog](CHANGELOG.md)
- [Report a bug](https://github.com/imyako/soe-auto-clip/issues/new?template=bug_report.yml)
- [Suggest a feature](https://github.com/imyako/soe-auto-clip/issues/new?template=feature_request.yml)

## License

No license file has been published for this repository. GitHub visibility alone does not grant permission to reuse, redistribute, or publish modified copies. A license should be selected by the project owner before third-party reuse is allowed.

## Project status

SOE is actively being developed. CI and package checks are automated, but those checks are not a substitute for validating the full editing and publishing workflow on the target Windows PC. Performance-based learning and reliable end-to-end editing remain active engineering milestones.

---

<div align="center">

**SOE Auto-Clip** · Made by YaKo

*Better moments. Better edits. A smarter workflow.*

</div>
