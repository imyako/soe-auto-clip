# SOE on macOS

## Install and open

SOE for macOS is a portable application bundle distributed as a ZIP, not a `.pkg` installer. The app already contains the runtime, its native Rust core, and the command-line tools used for source discovery and media processing.

1. Download the matching architecture from the [latest release](https://github.com/imyako/soe-auto-clip/releases/latest): `SOE-macOS-arm64.zip` for Apple Silicon. Intel Macs are not supported.
2. Extract the ZIP and move `SOE.app` to Applications.
3. On first launch, Control-click `SOE.app` in Finder and choose **Open** if macOS blocks an app from an unidentified developer.

There is no separate Homebrew, Python, FFmpeg, FFprobe, yt-dlp, or Deno installation step.

## First run

**Opening SOE does not start a scan.** The dashboard loads and waits for you to click **Scan**. Scheduled scouting is disabled by default; you can explicitly enable a 1, 3, 6, 12, or 24-hour interval in the dashboard. After you enable a schedule, its first run waits the full selected interval.

The **SOE setup check** panel reports whether the bundled yt-dlp, Deno, FFmpeg, FFprobe, and native Rust core are ready, including executable versions. YouTube discovery uses `Contents/MacOS/tools/yt-dlp` with the bundled `Contents/MacOS/tools/deno` runtime. The dashboard includes **Test YouTube discovery**, a metadata-only check that does not download or edit videos. Twitch discovery reads the public GTA VI category clip directory, and public clip downloads use yt-dlp. Neither step requires a Twitch account, Client ID, OAuth token, or channel permissions.

The Whisper speech model is downloaded automatically the first time SOE starts editing a clip. This download is separate from source discovery. Creator-reaction exports also require a local Ollama service with the `qwen3.5:9b` vision model installed. SOE reports readiness in the setup panel and intentionally refuses to export a clip when visual verification is unavailable. Install the Ollama desktop app once from https://ollama.com/download. Then press **Set up Visual AI automatically** in SOE. SOE starts the Ollama service, downloads `qwen3.5:9b`, shows progress, and verifies the model. You do not need to run a Terminal command. The download is several gigabytes, so SOE asks for confirmation first.

## Troubleshooting a scan

- Open **SOE setup check** and confirm yt-dlp and Deno are present, executable, and show versions. If either is missing, close SOE and reinstall the latest ZIP that matches your Mac's processor.
- Click **Test YouTube discovery** first. It reports raw search entries, eligible candidates, filter counts, and extractor errors without downloading anything. Include the visible diagnostic details and the log at `~/Library/Application Support/YaKo/SOE/logs/soe.log` when reporting a failure.
- After clicking **Scan**, read the live status and discovery diagnostics. A scan with zero candidates now explains whether the search returned no entries, titles were filtered, or YouTube's extractor failed; it is not silently reported as a successful empty scan.
- Twitch public GTA VI clips are discovered and downloaded without a Twitch account connection. YouTube public-source discovery does not require a YouTube account connection; YouTube sign-in is only used later for channel publishing or analytics.
- Use **Refresh status** after correcting a setup issue and try a new manual scan.

The full log is at:

`~/Library/Application Support/YaKo/SOE/logs/soe.log`

SOE preferences, downloads, OAuth credentials, and working files are stored under:

`~/Library/Application Support/YaKo/SOE`

Finished videos are saved to:

`~/Movies/clips`

macOS builds are not notarized with a Developer ID. Download updates by replacing the old app with the new matching ZIP build; your SOE user-data folder and finished clips remain separate from the app bundle.
