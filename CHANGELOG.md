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

## SOE Core 0.4.0

- Added a native Rust WAV profiler for one-second PCM16 RMS and peak windows plus a linear-interpolated 90th-percentile baseline.
- Routed the editor's audio-event analysis through SOE Core with an equivalent standard-library Python fallback for missing, invalid, or unsupported native runs.
- Added Rust unit tests for PCM16 profiling and invalid WAV data, plus Python bridge tests for native, fallback, and malformed-output behavior.
- Kept candidate-window generation and transcript/audio scoring in the Rust pipeline already merged in PR #13.

## YouTube discovery reliability

- Bundle Deno v2.9.9 with Windows, macOS Apple Silicon, and macOS Intel builds for current yt-dlp YouTube challenge solving.
- Verify the Deno release archive against its published SHA-256 checksum during packaging.
- Pass the bundled JavaScript runtime explicitly to YouTube metadata search and source downloads.
- Stop silently suppressing extractor errors and show discovery diagnostics when no eligible candidates are found.
- Add a metadata-only **Test YouTube discovery** button and show yt-dlp/Deno versions in setup health.
- Keep startup manual: the diagnostic button does not download or edit media; only **Scan** starts the full workflow.
