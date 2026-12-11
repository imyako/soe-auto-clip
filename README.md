# SOE Auto-Clip

SOE is a Windows-first gaming clip discovery, editing, review, and publishing application.

## Project goals
- Discover and process eligible gaming footage.
- Produce vertical short-form edits with captions and licensed music.
- Support authorized YouTube uploads.
- Install signed/versioned application releases without manual file replacement.

## Local development
1. Install Python 3.11+ and FFmpeg.
2. Keep credentials and local media outside version control.
3. Run the Windows launcher from the application folder.

## Releases and updates
Stable releases are published as GitHub Releases. The Windows updater should check the latest stable release, verify its SHA-256 manifest, back up managed application files, preserve user data and credentials, install atomically, health-check startup, and roll back on failure.

## Security
Never commit OAuth tokens, Google client-secret JSON files, Twitch session data, `.env` files, private media, or generated output. Public YouTube publishing requires user-authorized OAuth and must respect YouTube API policies and source/music rights.

## Music note
The YouTube Shorts in-app Audio Library cannot be selected/attached through the public YouTube Data API upload endpoint. SOE can automatically mix tracks that the user has permission to download and use; Shorts-library selection requires the supported YouTube Shorts creation workflow.
