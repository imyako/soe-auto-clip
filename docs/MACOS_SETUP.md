# SOE on macOS

## Install and open

SOE for macOS is a portable application bundle distributed as a ZIP, not a `.pkg` installer. The app already contains the Python runtime, native Rust core, yt-dlp, the Deno JavaScript runtime used for current YouTube challenge solving, and the command-line media tools.

1. Download the matching architecture from the [latest release](https://github.com/imyako/soe-auto-clip/releases/latest): `SOE-macOS-arm64.zip` for Apple Silicon or `SOE-macOS-x64.zip` for Intel.
2. Extract the ZIP and move `SOE.app` to Applications.
3. On first launch, Control-click `SOE.app` in Finder and choose **Open** if macOS blocks an app from an unidentified developer.

There is no separate Homebrew, Python, Deno, FFmpeg, FFprobe, or yt-dlp installation step.

## First run

**Opening SOE does not start a scan.** The dashboard loads and waits for you to click **Scan**. Scheduled scouting is disabled by default; you can explicitly enable a 1, 3, 6, 12, or 24-hour interval in the dashboard. After you enable a schedule, its first run waits the full selected interval.

The **SOE setup check** panel reports whether yt-dlp, Deno, FFmpeg, FFprobe, and the native Rust core are ready, including yt-dlp and Deno versions. YouTube discovery uses `Contents/MacOS/tools/yt-dlp` with `Contents/MacOS/tools/deno`. Use **Test YouTube discovery** for a metadata-only check before a full scan; it does not download or edit videos. It reports the raw search count and how many entries SOE filtered out. Twitch discovery and processing are optional and require a valid connected Twitch account.

The Whisper speech model is downloaded automatically the first time SOE starts editing a clip. This download is separate from source discovery. A local Ollama installation is optional; transcript-based ranking remains available without it.

## Troubleshooting a scan

- Open **SOE setup check** and confirm yt-dlp is present and executable. If the app reports that the bundled tool is missing, close SOE and reinstall the latest ZIP that matches your Mac's processor.
- After clicking **Test YouTube discovery** or **Scan**, read the live status and diagnostic counts. A zero-candidate result now distinguishes an extractor failure, an empty YouTube response, and candidates filtered by SOE's GTA VI, ID, or duration rules.
- Twitch sources are searched only when a valid Twitch account is connected. YouTube public-source discovery does not require a YouTube account connection.
- Use **Refresh status** after correcting a setup issue and try a new manual scan.

The full log is at:

`~/Library/Application Support/YaKo/SOE/logs/soe.log`

SOE preferences, downloads, OAuth credentials, and working files are stored under:

`~/Library/Application Support/YaKo/SOE`

Finished videos are saved to:

`~/Movies/clips`

macOS builds are not notarized with a Developer ID. Download updates by replacing the old app with the new matching ZIP build; your SOE user-data folder and finished clips remain separate from the app bundle.
