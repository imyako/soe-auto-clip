<img src="assets/soe-github-banner.svg" alt="Crowned chrome SOE wordmark on a graphite and violet banner" width="100%" />

# SOE: Stream Optimization Engine

**A YaKo product.** SOE is a local-first desktop editor that turns gaming footage into vertical clips. It looks for the creator’s reaction, not just the gameplay.

**[Download Stable](https://github.com/imyako/soe-auto-clip/releases/latest)**

[Setup](#setup) · [What SOE does](#what-soe-does) · [Verified previews](#verified-previews) · [Help](#help)

## Setup

1. **Install the matching Stable package.** On Windows 10/11 x64, run `SOE-Setup.exe`. On Apple Silicon, unzip `SOE-macOS-arm64.zip` and move `SOE.app` to Applications. See [macOS setup](docs/MACOS_SETUP.md) for the first launch of the unnotarized app. Intel Macs aren’t supported.
2. **Set up Visual AI.** In SOE, follow the prompts for local Ollama and its `qwen3.5:9b` vision model. The Stable release includes media tools and SHA-256 checksums.
3. **Run a scan, then review the clips.** Scans do not start on launch. After a scan, open Editor Studio to preview, keep, reject, or delete exports. Deleting an export leaves its original source untouched.

## What SOE does

- **Finds sources.** Discover recent public YouTube videos and Twitch clips. Twitch clip discovery doesn’t require connecting a Twitch account.
- **Edits locally.** Uses speech, audio and visual cues to propose vertical clips with timed captions when available. If the evidence isn’t clear, SOE can skip a moment rather than label ordinary gameplay a reaction.
- **Leaves you in control.** Review clips before publishing. Only connect YouTube if you need publishing or analytics, and check whether automatic uploading is enabled. Use footage you have rights to edit and publish.

## Verified previews

[Browse Preview builds](https://github.com/imyako/soe-auto-clip/releases?q=soe-preview-&expanded=true) for testing upcoming fixes. Preview packages are separate from Stable and may have known issues. Use the [testing checklist](docs/TESTING_BUILD.md) when reporting a result.

## Help

[Report an issue](https://github.com/imyako/soe-auto-clip/issues) · [Development guide](docs/DEVELOPMENT.md) · [Architecture](docs/ARCHITECTURE.md) · [Clipping guide](docs/SOE_CLIPPING_SKILL.md)

[Contributing](CONTRIBUTING.md) · [Security policy](SECURITY.md) · [Third-party notices](THIRD_PARTY_NOTICES.txt)
