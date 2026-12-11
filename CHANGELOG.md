# Changelog

Notable user-facing changes are recorded here. Dates use UTC.

## Unreleased

### Improved
- Consolidated runtime modules under `src/` and moved the dashboard into `assets/`.
- Replaced the old batch/PowerShell launchers in the public root with the single Windows installer workflow.
- Kept the Releases page to the current automated build while preserving semantic-version releases.

### Added
- Rust SOE Core sidecar for native local media indexing, with an automatic Python fallback.
- Cargo tests and CI coverage for the Rust engine and Python bridge.
- Persistent automatic scouting settings, enabled by default.
- Dashboard controls to pause/resume scheduled scans and choose a 1, 3, 6, 12, or 24-hour interval.
- A visible next-scan time and an automation status indicator.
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
