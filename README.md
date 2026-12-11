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
| **Automatic scouting** | Starts shortly after launch, then repeats on a saved 1–24 hour cadence while the desktop app is open. |
| **Discovery** | Searches configured GTA creator/highlight queries and ranks public candidates by freshness and view momentum. |
| **Moment analysis** | Combines transcript, pacing, scene changes, and audio-event evidence to identify candidate moments. |
| **Vertical editing** | Builds short-form edits with captions and a mobile-first frame. |
| **GTA learning** | Combines creator feedback with verified per-video YouTube Analytics after a minimum sample threshold; adjustments stay local, bounded, and explainable. |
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

### Windows application

1. Download **SOE-Setup.exe** from [the latest release](https://github.com/imyako/soe-auto-clip/releases/latest).
2. Run the installer. It installs SOE, FFmpeg, FFprobe, and yt-dlp and creates a Start Menu shortcut.
3. Open **SOE Auto-Clip** from the Start Menu. The shortcut checks for a verified update before launching the app.

You do not need to install Python or FFmpeg separately. SOE keeps settings, credentials, downloads, and rendered clips under your local application data so app updates do not overwrite them. The first transcription may download the selected Whisper model. A local Ollama installation is optional; SOE can continue without it.

The repository's source/developer workflow remains available below for contributors who prefer to run the Python scripts directly.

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

### Google / YouTube publishing and learning
YouTube requires channel-owner authorization. For automatic upload and audience learning, connect your channel once from SOE using a Google Desktop OAuth client. The Google Cloud project needs **YouTube Data API v3** and **YouTube Analytics API** enabled, with upload and read-only Analytics access authorized.

SOE stores the credential and token locally. New uploads default to **Private**. When an upload succeeds, SOE links its output ID to the returned YouTube video ID and can collect per-video analytics without manual ID entry.

### Shorts music
The default workflow generates an original instrumental and can automatically upload the finished edit through your authorized channel. SOE can also discover charting songs and recommend matches. The official Shorts catalogue is not exposed as a track-selection feature in the YouTube upload API; choosing **Official YouTube Shorts music** is an optional recommended exception that holds the clip for the creator to add licensed audio through YouTube's Shorts Audio Picker.

## The learning system

SOE uses two separate learning signals. Creator keep/reject feedback updates local style preferences. Audience-performance learning links each SOE output to a YouTube video, imports daily metrics for the first full day and first seven full reporting days, and compares clips within the local cohort. Audience adjustments remain off until at least five videos each have a complete seven-day report and at least 30 engaged views. Adjustments are bounded and sample-size weighted; missing metrics are never treated as zero. This updates ranking preferences, not the underlying language or vision model weights.

See [SOE Clipping Skill](SOE_CLIPPING_SKILL.md) and [Learning Roadmap](docs/ROADMAP.md).

## Project layout

```text
soe-auto-clip/
├── .github/                 # CI, releases, issue forms, Dependabot
├── assets/                  # Repository branding
├── docs/                    # Architecture, development, roadmap
├── tests/                   # Automated tests
├── installer/               # Single-file Windows installer recipe
├── CHANGELOG.md
├── CONTRIBUTING.md
├── SECURITY.md
├── soe_app.py                # Packaged Windows app entry point
├── soe_bootstrap.py           # Verified automatic updater
├── soe_paths.py               # Shared source/installed data paths
├── soe_twitch_auto_ingest.py
├── soe_clip_factory.py
├── soe_learning.py
├── soe_youtube_analytics.py
├── soe_automation.py
├── soe_music_trends.py
├── soe_youtube_uploader.py
├── soe_setup.py              # Source-development setup helper
├── soe_updater.py            # Legacy ZIP updater for older installs
├── twitch_auto.html
├── THIRD_PARTY_NOTICES.txt
├── requirements.txt
├── START_SOE.bat
├── INSTALL_SOE.bat
└── INSTALL_SOE.ps1
```

The Python modules remain visible in this repository as the auditable source project. Windows users install and launch the single SOE-Setup.exe; they do not need to open or run the source files individually.

## Development & quality checks

```powershell
py -3 -m pip install -r requirements.txt
py -3 -m unittest discover -s tests -v
```

GitHub Actions checks Python compilation, runs the test suite, validates dashboard JavaScript, verifies the Windows installer inputs, builds SOE.exe and SOE-Updater.exe, bundles FFmpeg/FFprobe/yt-dlp, and publishes a checksum-verified SOE-Setup.exe. Successful main-branch CI runs trigger a release; older stable releases are removed so the Releases page retains one current download.

The first Windows installer build still needs a real-machine smoke test: first launch, bundled FFmpeg DLL loading, model download, a permitted source download, successful rendering, OAuth sign-in, automatic upload, and the optional Shorts Audio Picker handoff.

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

SOE is actively being developed. The Windows release is built as a native app and a single installer, with bundled media utilities and a verified update check. CI and package checks are automated, but they are not a substitute for validating the full editing and publishing workflow on a real Windows PC.

---

<div align="center">

**SOE Auto-Clip** · Made by YaKo

*Better moments. Better edits. A smarter workflow.*

</div>
