# SOE test build checklist

This branch keeps the graphite/violet SOE workspace, three-column Editor Studio, and Reject / Delete / Keep Clip Inspector. It is intended for Windows and macOS test builds.

## First launch

1. Install the current SOE desktop build.
2. Confirm it opens to Editor Studio without starting a scan.
3. Confirm the custom accent color control works and persists after restarting SOE.
4. Open Settings and verify the bundled tools and Rust Core report their runtime status.

## Scan and review

1. Click Scan manually and confirm the newest eligible videos are considered first.
2. Click Cancel during discovery, download, or editing. Wait for the status to become Cancelled, then click Scan again without restarting SOE.
3. Verify scheduled scans remain paused until explicitly enabled. If enabled, the first scheduled scan waits the full selected interval.
4. Open a finished clip in Editor Studio and test Reject, Delete, and Keep. Delete must remove only the SOE export and generated sidecars, not the source video.

## YouTube OAuth

1. Import a Google Desktop OAuth JSON once.
2. Restart SOE. It must not open Google automatically.
3. Click Connect saved Google account only when ready to authorize or re-authorize YouTube.

## Live Twitch monitor

1. Start it only on a channel you own or have permission to record.
2. Confirm audio/chat signals and the speech transcription status update independently of Manual Scan.
3. Confirm a detected moment enters the normal editor and rights-review queue.
4. Stop the live monitor and verify that a separate manual or scheduled scan is not cancelled.

## Upload-Post (optional)

1. Add your Upload-Post API key, profile name, and selected platforms in Publishing.
2. Use Save & test connection. The key should be stored in the OS credential vault, not a readable SOE JSON file.
3. Approve source rights and the final edit in SOE's publishing queue.
4. Send one approved clip and verify the request ID, platforms, and status. For an uncertain response, check provider status before retrying; retries must retain the same Idempotency-Key.

Upload-Post delivery cannot be live-tested until the owner connects an account and an API key. SOE does not ship shared credentials.

## Report test results

Include the OS and architecture, SOE build tag, scan diagnostics, live-monitor diagnostics, and the exact action that failed. Do not send OAuth JSON, API keys, tokens, or the full SOE review_data folder.