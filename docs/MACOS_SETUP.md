# SOE on macOS

## Install and open

SOE for macOS is a portable application bundle distributed as a ZIP, not a `.pkg` installer. The app already contains the runtime, its native Rust core, and the command-line tools used for source discovery and media processing.

1. Download the matching architecture from the [latest release](https://github.com/imyako/soe-auto-clip/releases/latest): `SOE-macOS-arm64.zip` for Apple Silicon or `SOE-macOS-x64.zip` for Intel.
2. Extract the ZIP and move `SOE.app` to Applications.
3. On first launch, Control-click `SOE.app` in Finder and choose **Open** if macOS blocks an app from an unidentified developer.

There is no separate Homebrew, Python, FFmpeg, FFprobe, or yt-dlp installation step.

## First run

The SOE dashboard starts its first public-source scan shortly after launch. The **SOE setup check** panel reports whether the bundled yt-dlp, FFmpeg, FFprobe, and native Rust core are ready. YouTube discovery uses the bundled `Contents/MacOS/tools/yt-dlp` executable.

The Whisper speech model is downloaded automatically the first time SOE starts editing a clip. This download is separate from the initial source scan. A local Ollama installation is optional; transcript-based ranking remains available without it.

If a scan stops with an error, use **Refresh status** and read the error details shown in the dashboard. The full log is at:

`~/Library/Application Support/YaKo/SOE/logs/soe.log`

SOE preferences, downloads, OAuth credentials, and working files are stored under:

`~/Library/Application Support/YaKo/SOE`

Finished videos are saved to:

`~/Movies/clips`

macOS builds are not notarized with a Developer ID. Download updates by replacing the old app with the new matching ZIP build; your SOE user-data folder and finished clips remain separate from the app bundle.