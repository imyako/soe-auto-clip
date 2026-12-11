<div align="center">

<img src="assets/soe-readme-hero.svg" alt="SOE — A YaKo product, a static graphite and violet Stream Optimization Engine brand banner" width="100%" />

<img src="assets/soe-mark.svg" alt="SOE mark" width="68" />

<img src="assets/soe-features.svg" alt="Static SOE feature strip: Auto Clip, AI Edit, Captions, Music and SFX, editorial score, YouTube publishing, and native Windows/macOS apps" width="100%" />

# SOE — Stream Optimization Engine

**A YaKo product**

*Find the moment. Shape the story. Publish with confidence.*

SOE is a local-first AI video clipping and editing desktop app for Windows and Apple Silicon macOS. It helps creators discover gaming-video moments, analyze Twitch live streams, identify verified creator reactions, turn them into vertical short-form videos, add captions and music, review every export, and prepare YouTube publishing.

[![CI](https://github.com/imyako/soe-auto-clip/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/imyako/soe-auto-clip/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/imyako/soe-auto-clip?display_name=tag&label=latest%20release)](https://github.com/imyako/soe-auto-clip/releases/latest)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Rust](https://img.shields.io/badge/Rust-native%20core-000000?logo=rust&logoColor=white)](https://www.rust-lang.org/)
[![Windows + macOS](https://img.shields.io/badge/platform-Windows%20%7C%20macOS-8b5cf6)](#downloads)

[**Windows installer**](https://github.com/imyako/soe-auto-clip/releases/latest/download/SOE-Setup.exe) · [**macOS Apple Silicon**](https://github.com/imyako/soe-auto-clip/releases/latest/download/SOE-macOS-arm64.zip) · [**Documentation**](docs/)

</div>

---

## Search keywords

SOE is an AI clip maker, automatic video clipper, Twitch clipper, livestream highlight detector, gaming video editor, vertical video editor, Shorts editor, and creator publishing workflow. It is built for creators who want to find stream highlights, make short-form clips, add captions, and prepare videos for YouTube from a Windows PC or Apple Silicon Mac.

## The studio

<img src="assets/soe-studio-preview.svg" alt="Static interface illustration showing the SOE Studio workspace, clip preview, timeline, and clip inspector" width="100%" />

SOE brings source discovery, assisted editing, finished-clip review, publishing preparation, and creator learning into one desktop workspace. The editor is built around a persistent preview and a practical review decision: keep the style, reject it, or delete the generated export.

## What is included

| Workspace | What it does |
| --- | --- |
| **Discover** | Searches recent public YouTube uploads and public Twitch GTA VI category clips, ranking candidates using freshness, momentum, and relevance evidence. Twitch discovery and public clip downloads do not require a Twitch account connection. |
| **AI-assisted editing** | Analyzes transcripts, pacing, scene changes, and audio signals to identify candidate moments and prepare vertical edits. |
| **Captions** | Builds timed caption tracks and SRT sidecars when caption data is available. |
| **Music & audio** | Supports generated original instrumentals, local music you are licensed to use, and a handoff to the official YouTube Shorts Audio Picker. |
| **Clip review** | Review one finished clip at a time. Keep and reject actions teach local style preferences; Delete removes the SOE export and generated sidecars, not the original source. |
| **Publishing** | Prepares titles, descriptions, tags, and hashtags. YouTube uploads use the channel owner's own OAuth authorization and publishing approval checks. |
| **Learning** | Separates creator keep/reject feedback from scan observations and mature, linked YouTube Analytics. Missing metrics are not treated as zero. |
| **Native desktop** | Ships as a Windows installer and self-contained macOS app ZIPs, with bundled media utilities and Deno-backed YouTube discovery. The product remains Python-led, with a native Rust helper for selected performance-sensitive media tasks. |

## Manual scan by default

**SOE does not start scanning when the app opens.** The dashboard loads first and waits for you to click **Scan**.

Scheduled scouting is optional and starts disabled. You can explicitly enable a 1, 3, 6, 12, or 24-hour interval in the dashboard; after enabling it, the first scheduled run waits the full selected interval. Manual Scan remains available either way.

## Downloads

| Platform | Package | Install |
| --- | --- | --- |
| **Windows 10/11** | [SOE-Setup.exe](https://github.com/imyako/soe-auto-clip/releases/latest/download/SOE-Setup.exe) | Run the installer and open SOE from the Start Menu. Python and FFmpeg do not need to be installed separately. |
| **macOS — Apple Silicon** | [SOE-macOS-arm64.zip](https://github.com/imyako/soe-auto-clip/releases/latest/download/SOE-macOS-arm64.zip) | Extract, move `SOE.app` to Applications, then open it. |

macOS support is for Apple Silicon only; Intel Macs are not supported. Packages are currently not notarized with a Developer ID certificate. On first launch, Finder may require Control-click → **Open**. The macOS app includes SOE, FFmpeg, FFprobe, yt-dlp, Deno, and the Rust core.

## Local AI team (experimental)

SOE uses Faster-Whisper for transcription, a primary local vision editor, and a blind second opinion for reaction candidates. The second opinion can veto a clip, never rescue a rejected one. The inspector records both verdicts and model names. For a different vision model, optionally run `ollama pull gemma3:4b`; SOE detects that installed model automatically. Otherwise it explicitly identifies a same-model second opinion. No extra model is downloaded without user action. Keep/Reject updates local preference memory and model-attributed creator agreement; it does not fine-tune weights or establish model accuracy. See [AI research and validation](docs/AI_TEAM_RESEARCH.md).

## First run

1. Install or extract the package for your operating system.
2. Open SOE. It opens in its own desktop window.
3. Review the dashboard and click **Scan** when you are ready.
4. Open **SOE Editor Studio** to preview finished edits.
5. Use **Reject**, **Delete**, or **Keep** on each clip. Delete is limited to SOE-generated exports and sidecars; original source files are left untouched.
6. Check **SOE setup**. Creator-reaction exports require Ollama with the `qwen3.5:9b` vision model; the panel reports readiness and offers **Set up Visual AI automatically**. After you install the Ollama desktop app once, SOE starts its local service, downloads the vision model with progress, and verifies it. SOE refuses to export unverified gameplay as a creator reaction.
7. Connect YouTube only when you want channel publishing or analytics. New uploads default to Private; publishing remains subject to rights confirmation and final approval.

## How SOE is built

<img src="assets/soe-workflow.svg" alt="Static SOE product workflow: discover, analyze, edit, then review and publish" width="100%" />

SOE's desktop application, dashboard backend, source discovery, orchestration, AI-assisted editing, publishing, analytics, and integration logic are Python-led. The native Rust helper accelerates selected deterministic media tasks: media indexing, FFprobe inspection, PCM audio-energy profiling, batched transcript scoring, and FFmpeg orchestration. The Python bridge keeps compatible fallbacks so SOE remains usable if the native helper is missing or cannot process an input. Deno is bundled only as the JavaScript runtime yt-dlp uses for current YouTube discovery; it does not change SOE's main implementation language.

## Project structure

```text
soe-auto-clip/
├── .github/          # CI, release builds and contribution templates
├── assets/           # Dashboard, static brand artwork and previews
├── docs/             # Architecture, setup, branding and roadmap
├── installer/        # Windows installer recipe
├── rust/soe-core/    # Native Rust media engine
├── scripts/          # Build and maintenance utilities
├── skills/           # Versioned editorial and publishing playbooks
├── src/              # Desktop app, discovery, editing and integrations
├── tests/            # Python and product-behavior tests
├── README.md
├── requirements.txt
└── THIRD_PARTY_NOTICES.txt
```

## Development

```bash
python -m pip install -r requirements.txt
cargo test --manifest-path rust/soe-core/Cargo.toml
python -m unittest discover -s tests -v
```

For the detailed setup and architecture notes, see [Development](docs/DEVELOPMENT.md), [Architecture](docs/ARCHITECTURE.md), and [macOS setup](docs/MACOS_SETUP.md).

## Product guardrails

- A score is an editorial ranking signal, not a promise of views or virality.
- Discovery does not grant reuse rights. Public availability and attribution alone are not permission.
- No public YouTube upload happens without the account owner's authorization and the required publishing approval.
- OAuth credentials, tokens, downloads, review data, and finished edits stay in the local user-data folders; never commit them.

## Documentation

- [Architecture & data flow](docs/ARCHITECTURE.md)
- [Brand system & assets](docs/BRANDING.md)
- [Development guide](docs/DEVELOPMENT.md)
- [macOS setup](docs/MACOS_SETUP.md)
- [Product roadmap](docs/ROADMAP.md)
- [SOE clipping skill](docs/SOE_CLIPPING_SKILL.md)
- [SOE runtime skills](skills/)

---

<div align="center">

**SOE** · A YaKo product

*Better moments. Better edits. A calmer creator workflow.*

</div>
