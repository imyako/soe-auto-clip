<div align="center">

<img src="assets/soe-logo-animation.gif" alt="Animated SOE metallic logo reveal with a violet orbital sweep" width="720" />

<img src="assets/soe-mark.svg" alt="Static SOE app icon" width="72" />

# SOE — Stream Optimization Engine

<sub>**A YaKo product · Made by YaKo**</sub>

**Discover the moment. Shape the story. Learn what works.**

A cross-platform, local-first AI editing and discovery workspace for gaming creators — focused on GTA 6.

[![CI](https://github.com/imyako/soe-auto-clip/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/imyako/soe-auto-clip/actions/workflows/ci.yml)
[![Latest Release](https://img.shields.io/github/v/release/imyako/soe-auto-clip?display_name=tag&label=stable%20build)](https://github.com/imyako/soe-auto-clip/releases/latest)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Rust](https://img.shields.io/badge/Rust-native%20core-000000?logo=rust&logoColor=white)](https://www.rust-lang.org/)
[![Platform](https://img.shields.io/badge/platform-Windows%20%2B%20macOS-0078D4?logo=apple&logoColor=white)](#windows-installation)

[**Install SOE**](https://github.com/imyako/soe-auto-clip/releases/latest) · [**Latest Release**](https://github.com/imyako/soe-auto-clip/releases/latest) · [**Documentation**](docs/)

</div>

---

## ✦ What is SOE?

SOE is a local-first clip discovery and editing application. It scouts public GTA videos, analyzes candidate moments, creates vertical edits, and gives the creator tools to review the results. Its long-term direction is an adaptive clipping assistant that learns from creator feedback and the performance of the creator's own channel.

**The goal is not to flood a channel with clips. The goal is to find the moments worth watching, edit them clearly, and improve the process with evidence.**

## Product areas

| Area | What it does |
| --- | --- |
| **Automatic scouting** | Finds GTA 6 videos and Twitch category clips, then repeats on a saved 1–24 hour cadence while the desktop app is open. |
| **Discovery** | Searches configured GTA creator/highlight queries and ranks public candidates by freshness and view momentum. |
| **Moment analysis** | Combines transcript, pacing, scene changes, and audio-event evidence to identify candidate moments. |
| **Vertical editing** | Builds short-form edits with captions and a mobile-first frame. OCR checks the original source first and suppresses SOE captions when burned-in subtitles are already present. |
| **GTA 6 learning** | Combines creator feedback with verified per-video YouTube Analytics after a minimum sample threshold; adjustments stay local, bounded, and explainable. |
| **Shorts music research** | Reads public YouTube Shorts chart data and recommends tracks by clip style. The licensed track is selected in YouTube's Shorts Audio Picker. |
| **Publishing** | Supports user-authorized YouTube uploads through the official Data API when the selected music workflow permits it. |
| **Native core** | Uses a bundled Rust-first engine for media indexing, stream inspection, batched transcript scoring, and FFmpeg command orchestration. Python compatibility fallbacks and Python-only ML/platform integrations remain. |
| **Local desktop app** | Opens in its own native window and includes an in-app video gallery for finished edits. |
| **Safe updates** | Installs verified GitHub Releases while preserving user data and credentials. |

## ✧ Animated product pipeline

<div align="center">

<img src="assets/soe-workflow-animation.gif" alt="SOE pipeline: discover public sources, process and score with Rust Core, edit with AI-assisted tools, then review and publish" width="960" />

</div>

The animation is a compact overview of the actual pipeline—not a fabricated app screenshot. It shows the Rust-first processing stage separately from the Whisper and other AI integrations.

## ✧ How it works

```text
Public GTA sources
       │
       ▼
Discovery & source ranking
       │
       ▼
Rust Core ── indexing · stream probing · candidate scoring · FFmpeg orchestration
       │
       ▼
Python adapter + AI/platform integrations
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

You do not need to install Python or FFmpeg separately. SOE uses the YaKo brand mark as its Windows and macOS application icon and in the app header. It opens in its own Windows desktop window (it does not require a normal browser tab). Settings, credentials, downloads, and working files stay under `%LOCALAPPDATA%\\YaKo\\SOE`; finished video exports are saved to `%USERPROFILE%\\Videos\\clips` so they appear in your Windows Videos library. App updates do not overwrite either location. The first transcription may download the selected Whisper model. A local Ollama installation is optional; SOE can continue without it.

The Windows installer bundles the native SOE Core executable and desktop WebView integration. The app uses Rust SOE Core first for file indexing, media inspection, and deterministic candidate scoring. Its Python adapter provides compatible fallbacks if the native command is unavailable or fails. FFmpeg still performs media decoding and rendering. Faster-Whisper, Ollama, and OAuth/platform APIs remain Python integrations until there is a practical native replacement.

### Developer run from a source checkout

```powershell
py -3 -m pip install -r requirements.txt
cargo build --release --manifest-path rust/soe-core/Cargo.toml
$env:PYTHONPATH = (Join-Path $PWD "src")
py -3 src/soe_app.py
```

The source checkout is for development. Normal Windows use is through the single installer above.


## macOS application

SOE is distributed as a self-contained `.app` bundle inside a ZIP for both Apple Silicon (arm64) and Intel (x64) Macs. It is not a `.pkg` installer or a setup wizard; the app and required command-line media tools are already bundled.

1. Open the [latest release](https://github.com/imyako/soe-auto-clip/releases/latest).
2. Download the ZIP that matches your Mac: `SOE-macOS-arm64.zip` for Apple Silicon or `SOE-macOS-x64.zip` for Intel.
3. Extract it and move `SOE.app` into Applications.
4. On first launch, macOS may require Control-clicking the app and choosing **Open** because release builds are not notarized with a Developer ID certificate.

The macOS app bundles SOE, yt-dlp, FFmpeg, FFprobe, and the Rust core, and opens in its own desktop window. No Homebrew, Python, or separate media-tool installation is required. The first transcription downloads the Whisper model automatically when SOE begins editing its first clip; this is separate from source discovery. A local Ollama installation is optional. Working settings and credentials live under `~/Library/Application Support/YaKo/SOE`; diagnostic logs are in `~/Library/Application Support/YaKo/SOE/logs/soe.log`; finished exports go to `~/Movies/clips`. The dashboard's SOE setup check confirms the bundled tools are present. macOS updates are installed by downloading a newer release ZIP; Windows keeps its automatic updater.

macOS packages are currently unsigned/not notarized with a Developer ID. The first launch may require Control-click → **Open** in Finder.

## Rolling back a Windows release

Previous GitHub releases are retained rather than deleted. Before installing an older version, open SOE → **Updates and rollback**, turn off automatic Windows updates, and save the setting. Then open [all releases](https://github.com/imyako/soe-auto-clip/releases), download the earlier `SOE-Setup.exe`, and install it. Launch it with **SOE Auto-Clip (No update check)** from the Start Menu; this opens `SOE.exe` directly instead of running the version-checking launcher. The normal shortcut resumes the update check when you are ready to upgrade.

## Dashboard setup

### Automatic scouting
SOE starts its first discovery and editing run shortly after launch. By default, it repeats every **6 hours** while the desktop app is open. The dashboard lets you pause/resume future scheduled runs and choose a 1, 3, 6, 12, or 24-hour cadence. Pausing automation does not interrupt an export already in progress; manual scans remain available.

### YouTube discovery
SOE searches for GTA 6 / Grand Theft Auto VI content. Titles explicitly about GTA V alone are filtered out. Public YouTube discovery does not require connecting a YouTube account. It does not use browser cookies or bypass private, age-gated, DRM-protected, or sign-in-only sources. Only process sources you have permission to use.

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
├── assets/        # Dashboard, app marks, wordmark and README animations
├── docs/          # Architecture, roadmap, development guide
├── installer/     # Windows installer recipe
├── rust/soe-core/ # Native Rust media-indexing engine
├── src/           # SOE app, editor, automation and integrations
├── tests/         # Automated tests
├── README.md
├── requirements.txt
└── THIRD_PARTY_NOTICES.txt
```

The root stays focused on the product. Implementation modules live under `src/`; the dashboard and product mark are under `assets/`; documentation and tests stay in their own folders. Windows users install with SOE-Setup.exe; Mac users download the ZIP for their processor.

## Development & quality checks

```powershell
py -3 -m pip install -r requirements.txt
py -3 -m unittest discover -s tests -v
```

GitHub Actions tests the Rust core, checks Python compilation, runs the Python suite against the built native scanner, validates dashboard JavaScript, and builds Windows plus macOS desktop packages. Releases include checksummed Windows and macOS assets. Previous releases are retained permanently so an earlier installer can be recovered if a newer build has a regression.

Each platform still needs a real-machine smoke test: first launch, media-tool loading, model download, a permitted GTA 6 source download, successful rendering and in-app playback, OAuth sign-in, automatic upload, and the optional Shorts Audio Picker handoff.

## Privacy & local data

SOE stores its working preferences, learning profile, tokens, queues, and downloaded media locally. Finished edits are saved to the system media library: `Videos\\clips` on Windows and `~/Movies/clips` on macOS. The in-app Finished edits section includes playback controls for rendered clips. Do not commit `review_data/`, `.env`, OAuth JSON, tokens, private media, music files, or generated outputs. The repository's `.gitignore` excludes the main local-data locations.

## Documentation

- [Architecture & data flow](docs/ARCHITECTURE.md)
- [Brand assets & visual guide](docs/BRANDING.md)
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

SOE is actively being developed. Windows releases are packaged as a native app and installer; macOS releases are packaged as Apple Silicon and Intel app bundles. Media utilities are bundled. Windows has a verified update check; macOS currently uses manual release downloads. CI and package checks are automated, but they are not a substitute for validating the full editing and publishing workflow on a real Windows PC.

---

<div align="center">

**SOE Auto-Clip** · Made by YaKo

*Better moments. Better edits. A smarter workflow.*

</div>


## SOE Skill Library

SOE includes versioned playbooks in `skills/` for discovery, editorial selection, short-form editing, captions, audio, metadata, trends, audience growth, rights and publishing, and performance learning. The desktop app bundles these resources and loads relevant skills during scanning, editing and publishing.

Research sources and the current platform workflow are documented in [SOE Publishing Research](docs/SOE_PUBLISHING_RESEARCH.md).
