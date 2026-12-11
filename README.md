# SOE Auto-Clip

SOE is a Windows-first gaming clip discovery, editing, and publishing project.

## Repository status

This repository is the source-of-truth for versioned SOE code. It currently contains the updater foundation and CI/release scaffolding. The existing local SOE application still needs its launcher and backend wired to the updater before updates can install without manual file replacement.

## Automatic update design

- GitHub Releases are the stable update channel.
- Release assets: `SOE-windows.zip` and `SOE-windows.zip.sha256`.
- The updater verifies SHA-256 before extracting.
- Existing user media, OAuth credentials, Twitch session data, logs, and local settings must remain outside update replacement.
- A future launcher integration must close the running server, apply the update, health-check startup, and roll back if startup fails.

## Development

- Python 3.11+
- FFmpeg
- YouTube upload dependencies are listed in `requirements-youtube.txt`.

## YouTube publishing

SOE can use the official YouTube Data API with user-authorized OAuth. Public publishing is opt-in through local settings. Respect YouTube API quota, channel restrictions, and rights to source footage and music.

## Music

SOE can mix music tracks the user has permission to download and use. The YouTube Shorts in-app Audio Library is not selectable through the public YouTube Data API upload endpoint; adding a Shorts-library track requires the supported Shorts creation workflow.

## Security

Never commit OAuth tokens, Google client-secret JSON, Twitch session data, `.env`, private media, or generated output.
