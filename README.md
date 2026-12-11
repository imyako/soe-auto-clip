<div align="center">

<img src="assets/soe-mark.svg" alt="SOE mark" width="112" />

# SOE Auto-Clip

<sub>**A YaKo product · Made by YaKo**</sub>

**Discover the moment. Shape the story. Learn what works.**

A Windows-first, local-first AI clipping workspace for gaming creators — starting with GTA.

[![CI](https://github.com/imyako/soe-auto-clip/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/imyako/soe-auto-clip/actions/workflows/ci.yml)
[![Latest Release](https://img.shields.io/github/v/release/imyako/soe-auto-clip?display_name=tag&label=stable%20build)](https://github.com/imyako/soe-auto-clip/releases/latest)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Rust](https://img.shields.io/badge/Rust-native%20core-000000?logo=rust&logoColor=white)](https://www.rust-lang.org/)
[![Platform](https://img.shields.io/badge/platform-Windows-0078D4?logo=windows&logoColor=white)](#windows-installation)

[**Install SOE**](https://github.com/imyako/soe-auto-clip/releases/latest) · [**Latest Release**](https://github.com/imyako/soe-auto-clip/releases/latest) · [**Documentation**](docs/)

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
| **Native core** | Uses a bundled Rust engine for local media indexing, with a Python compatibility fallback. |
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
Rust Core ── local media indexing · file metadata
       │
       ▼
Python orchestration + AI integrations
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

Audience-performance learning matches SOE output IDs to verified YouTube videos, imports the first full reporting day and seven-day reporting window, and uses bounded, cohort-backed ranking updates after at least five eligible clips are available.

## Windows installation

### Windows application

1. Download **SOE-Setup.exe** from [the latest release](https://github.com/imyako/soe-auto-clip/releases/latest).
2. Run the installer. It installs SOE, FFmpeg, FFprobe, and yt-dlp and creates a Start Menu shortcut.
3. Open **SOE Auto-Clip** from the Start Menu. The shortcut checks for a verified update before launching the app.

You do not need to install Python or FFmpeg separately. SOE opens in its own Windows desktop window (it does not require a normal browser tab). Settings, credentials, downloads, and working files stay under `%LOCALAPPDATA%\\YaKo\\SOE`; finished video exports are saved to `%USERPROFILE%\\Videos\\clips` so they appear in your Windows Videos library. App updates do not overwrite either location. The first transcription may download the selected Whisper model. A local Ollama installation is optional; SOE can continue without it.

The Windows installer bundles the native SOE Core executable and desktop WebView integration. The Python layer automatically falls back to its compatible scanner if the native engine is unavailable. FFmpeg still performs media decoding and rendering; Rust handles local file indexing and metadata scans.

### Developer run from a source checkout

```powershell
py -3 -m pip install -r requirements.txt
cargo build --release --manifest-path rust/soe-core/Cargo.toml
$env:PYTHONPATH = (Join-Path $PWD "src")
py -3 src/soe_app.py
```

The source checkout is for development. Normal Windows use is through the single installer above.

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

See [SOE Clipping Skill](docs/SOE_CLIPPING_SKILL.md) and [Learning Roadmap](docs/ROADMAP.md).

## Project layout

```text
soe-auto-clip/
├── .github/       # CI and automated Windows releases
├── assets/        # Dashboard and product branding
├── docs/          # Architecture, roadmap, development guide
├── installer/     # Windows installer recipe
├── rust/soe-core/ # Native Rust media-indexing engine
├── src/           # SOE app, editor, automation and integrations
├── tests/         # Automated tests
├── README.md
├── requirements.txt
└── THIRD_PARTY_NOTICES.txt
```

The root stays focused on the product. Implementation modules live under `src/`; the dashboard and product mark are under `assets/`; documentation and tests stay in their own folders. Windows users only need the single SOE-Setup.exe from Releases.

## Development & quality checks

```powershell
py -3 -m pip install -r requirements.txt
py -3 -m unittest discover -s tests -v
```

GitHub Actions tests the Rust core, checks Python compilation, runs the Python suite against the built native scanner, validates dashboard JavaScript, builds SOE.exe and SOE-Updater.exe, bundles the Rust core plus FFmpeg/FFprobe/yt-dlp, and publishes a checksum-verified SOE-Setup.exe. Successful main-branch CI runs trigger a release; older stable releases are removed so the Releases page retains one current download.

The first Windows installer build still needs a real-machine smoke test: first launch, bundled FFmpeg DLL loading, model download, a permitted source download, successful rendering, OAuth sign-in, automatic upload, and the optional Shorts Audio Picker handoff.

## Privacy & local data

SOE stores its working preferences, learning profile, tokens, queues, downloaded media, and rendered clips locally. Do not commit `review_data/`, `.env`, OAuth JSON, tokens, private media, music files, or generated outputs. The repository's `.gitignore` excludes the main local-data locations.

## Documentation

- [Architecture & data flow](docs/ARCHITECTURE.md)
- [Development guide](docs/DEVELOPMENT.md)
- [Product and engineering roadmap](docs/ROADMAP.md)
- [GTA clipping skill](docs/SOE_CLIPPING_SKILL.md)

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
