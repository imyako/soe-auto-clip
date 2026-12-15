# Changelog

All notable product changes are recorded here.

## Static YaKo visual refresh

- Replaced animated repository branding with static graphite-and-violet assets, including hero, feature strip, Studio preview, and workflow graphics.
- Keep the Releases page focused on the newest complete Windows/macOS build; superseded automated build releases are removed after a successful current build.
- Updated the dashboard to a consistent violet accent system and removed motion effects.
- Made manual scanning explicit in the interface and clarified the first scheduled-run delay.
- Consolidated update controls and clarified Reject / Delete / Keep clip review actions.

Notable user-facing changes are recorded here. Dates use UTC.

## Unreleased

### Added
- In This Town mode (its own Home button and menu item, separate from GTA clipping): the local AI writes a one-rule town story, Kokoro or the computer's voice narrates it, Whisper times one-word yellow and white captions, and SOE records the shots from a Roblox Studio playtest and renders a 1080x1920 Short.
- Optional Upload-Post multi-platform publishing adapter in the SOE publishing review flow.
- Upload-Post API keys are stored through the platform credential vault; request IDs and Idempotency-Keys are checkpointed before video upload, with explicit status reconciliation for uncertain results.
- Live Twitch monitor now transcribes short rolling speech windows locally and combines strong reaction phrases with audio-energy and public-chat spikes when selecting highlight moments.
- SOE dashboard adds Upload-Post profile/platform settings, schedule time, status refresh, and same-key retry controls while preserving the rendered three-column Editor Studio and Reject / Delete / Keep inspector.

### Improved
- Multi-platform publishing remains opt-in, requires the existing rights and final-edit approval gates, and uses asynchronous status checks instead of assuming an API acceptance means the post is live.
- Live capture, speech analysis, manual scans, and optional scheduled scans remain separate workers.


### Fixed
- YouTube discovery now passes a pinned, checksum-verified Deno runtime to yt-dlp on Windows and macOS.
- Removed silent extractor-error suppression; empty scans now expose raw-entry, filter, and extractor diagnostics.
- Added a one-click metadata-only YouTube discovery test in the dashboard and version reporting for the bundled tools.

### Improved
- Added Rust Core 0.4.0 PCM16 WAV audio profiling; the editor now computes one-second RMS/peak windows in Rust with a tested, dependency-free Python fallback.

### Improved
- Consolidated runtime modules under `src/` and moved the dashboard into `assets/`.
- Replaced the old batch/PowerShell launchers in the public root with the single Windows installer workflow.
- Kept Windows and macOS release packages consistently named and checksummed.

### Added
- Rust SOE Core sidecar for native local media indexing, with an automatic Python fallback.
- Cargo tests and CI coverage for the Rust engine and Python bridge.
- Persistent automatic scouting settings, disabled by default; manual scans begin only when the creator clicks Scan.
- Dashboard controls to explicitly enable or pause scheduled scans and choose a 1, 3, 6, 12, or 24-hour interval.
- A visible next-scan time and an automation status indicator; the first scheduled run waits the full selected interval.
- Three-button clip review actions: Reject, Delete the SOE export, or Keep; keyboard shortcuts support left/right review and Delete.
- Automated tests for default settings, persistence, validation, and recovery from a corrupt settings file.
- Contributor, security, issue-reporting, and pull-request guidance.

### Improved
- Dashboard visual hierarchy, responsive layout, interactive states, and keyboard focus visibility.
- Windows packaging now embeds the native Rust core inside SOE.exe.
- Windows release staging and CI validation for the new automation settings module.

### Notes
- The desktop app must remain open for its background scheduler to run.
- Pausing automation prevents future scheduled runs; it does not interrupt an active download or render.
- Automatic YouTube publishing remains subject to the creator's authorization and selected music workflow.
