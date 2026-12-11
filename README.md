<img src="assets/soe-mark.svg" alt="SOE logo" width="72" align="right" />

# SOE — Stream Optimization Engine

**A YaKo product**

SOE is a local-first desktop editor for turning gaming streams into vertical clips. It looks for moments worth sharing, with a focus on the creator’s reaction rather than raw gameplay.

[**Download stable**](https://github.com/imyako/soe-auto-clip/releases/latest) · [Download Preview](https://github.com/imyako/soe-auto-clip/releases/tag/soe-preview-57cc94b) · [Report an issue](https://github.com/imyako/soe-auto-clip/issues)

## Get started

| Platform | Package |
| --- | --- |
| Windows 10/11 x64 | Run `SOE-Setup.exe` and open SOE from the Start menu. |
| Apple Silicon macOS | Extract `SOE-macOS-arm64.zip` and open `SOE.app`. See [macOS setup](docs/MACOS_SETUP.md) for first-launch notes. |

Stable downloads include SHA-256 checksums and bundled media tools. Intel Macs are not supported. The Mac app is not notarized; see the first-launch guidance above. Preview is a separate test install. On Preview 57cc94b, check that automatic upload is off before connecting YouTube. See the [preview build checks](https://github.com/imyako/soe-auto-clip/actions/runs/48899562090).

1. Open **SOE setup**. Creator-reaction editing needs local Ollama and the `qwen3.5:9b` vision model. Install Ollama if needed, then follow the dashboard’s Visual AI setup prompts.
2. Choose **Scan** when you’re ready. SOE does not scan on startup. Scheduled scans are optional and start disabled.
3. Open **Editor Studio** to review finished clips. **Keep** and **Reject** record style feedback. **Delete** removes the generated export and its sidecars, not your original source file.

## From source to short

- **Discover.** Search recent YouTube uploads and public Twitch clips. Public Twitch discovery does not require a connected Twitch account.
- **Edit.** SOE uses speech, audio, and visual signals to find candidates and prepare vertical cuts. Timed captions are added when available. Reaction mode can skip moments that lack enough evidence; a model verdict is not proof of who spoke.
- **Review and publish.** Preview each export, then decide what to keep. Connect your YouTube account only when you want publishing or analytics. Use media you have rights to edit and publish.

<img src="assets/soe-studio-preview.svg" alt="Editor Studio illustration: clip library, vertical preview, timeline, and review controls" width="100%" />

*Editor Studio illustration. The installed interface may differ.*

## Project guides

| Looking for | Start here |
| --- | --- |
| Try a test build or verify a fix | [Download Preview](https://github.com/imyako/soe-auto-clip/releases/tag/soe-preview-57cc94b) · [Testing checklist](docs/TESTING_BUILD.md) |
| Run or change the source | [Development guide](docs/DEVELOPMENT.md) · [Architecture](docs/ARCHITECTURE.md) |
| Understand how clips are selected | [Clipping guide](docs/SOE_CLIPPING_SKILL.md) · [Runtime skills](skills/) |
| Contribute or report a vulnerability | [Contributing](CONTRIBUTING.md) · [Security policy](SECURITY.md) |

SOE uses Python for the desktop app and orchestration, with a Rust helper for selected media tasks. FFmpeg handles media processing, and Deno supports yt-dlp’s YouTube discovery. See [third-party notices](THIRD_PARTY_NOTICES.txt).
