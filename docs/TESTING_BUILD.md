# SOE test build checklist

This branch keeps the graphite/violet SOE workspace, three-column Editor Studio, and Reject / Delete / Keep Clip Inspector. It is intended for Windows and macOS test builds.

## First launch

1. Install the current SOE desktop build.
2. Confirm it opens to the Dashboard without starting a scan.
3. Confirm the custom accent color control works and persists after restarting SOE.
4. Open Settings and verify the bundled tools and Rust Core report their runtime status.

## Scan and review

1. Click Scan manually and confirm the newest eligible videos are considered first.
2. Click Cancel during discovery, download, or speech transcription. The stop request is not completion: wait for Cancelled and verify the owned worker has exited before starting another scan without restarting SOE.
3. Verify scheduled scans remain paused until explicitly enabled. If enabled, the first scheduled scan waits the full selected interval.
4. Open a finished clip in Editor Studio and test Reject, Delete, and Keep. Delete must remove only the SOE export and generated sidecars, not the source video.

## Creator-reaction release check

Use the packaged Windows and Apple Silicon macOS apps and short recordings you
own or have permission to process. Use the same two recordings on both:

1. **Genuine reaction:** A visible creator reacts to something in the game. The
   exported vertical clip should include the reaction and enough context for the
   payoff. Repeat with a stable side inset or split-screen setup and confirm
   the exported camera crop stays inside the panel. Clicking its reaction marker
   should seek to the evidence timestamp.
2. **Game dialogue with a silent facecam:** A character speaks excitedly while
   the creator remains silent. In creator-reaction mode this must not export.
   Verify that the skip is explained. Knowing the game is not proof of who spoke.
3. Cancel while media work is active, then start another scan without restarting.
   If Live Monitor is running independently, it must not be cancelled by Scan.
4. Save Keep or Reject after previewing. Confirm the saved status is visible;
   rejecting does not delete source footage. Verify that learning waits for
   explicit review feedback instead of treating an automated verdict as a vote.

Label these results as real-media, controlled-fixture, or startup-only. A mocked
review verifies the export rule, not a vision model's attribution accuracy. Do
not sign into a publishing provider or post media just to verify this flow.

## YouTube OAuth

1. Import a Google Desktop OAuth JSON once.
2. Restart SOE. It must not open Google automatically.
3. Click Connect saved Google account only when ready to authorize or re-authorize YouTube.

## Twitch Live Tracker

Open Live Monitor and try both GTA VI and All Twitch. The tracker shows public
streams ranked by current viewer count and links to the channel’s public clips.
It uses a Twitch developer app: set `SOE_TWITCH_APP_CLIENT_ID` and
`SOE_TWITCH_APP_ACCESS_TOKEN` only in the environment that starts SOE. [Create an
app access token](https://dev.twitch.tv/docs/authentication/getting-tokens-oauth/#client-credentials-grant-flow)
from your own private developer app; never commit a token or a client secret.
The tracker does not connect a viewer account, record, or publish.

Verify that a missing token shows setup guidance without interrupting manual
clip discovery. Selecting a channel must only fill the address, and must clear
any previous permission confirmation. Check that a throttled snapshot shows
when its viewer counts were checked instead of passing them off as current.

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

## Edit-ready sound

Under Settings → Notifications, confirm the edit-ready sound is on for a fresh
profile. With auto-upload off, render a new verified clip from an authorized
source. The quiet chime should play when the finished edit appears in the
library, even if SOE moves on to another source or the window isn't focused.
Reopening SOE, a scan with zero new edits, and a cancelled render before it
commits an output should stay silent. Turn the sound off, restart, and confirm
the mute setting persists. Test device audio separately on Windows and Mac.

## Windows update progress

In the Preview channel, confirm an update from Settings. The updater should
show bytes transferred and a percentage when the installer size is known, and
an indeterminate indicator with bytes transferred when it is not. Navigate away and
return to Settings; the same download should continue. Verification should be
shown separately from download, and Windows Setup must not open until the
installer's hash matches. Do not bypass update confirmation or security warnings.

## Download cache cleanup

In Settings → Download Cache, verify automatic cleanup is off in a fresh
profile. Start with a disposable test cache. The preview must list only
unchanged SOE YouTube copies at least 14 days old that have a successful edit
in SOE's archive. Originals, exports, downloads waiting for a retry, and
Twitch downloads are not eligible. Decline the first confirmation and check
that nothing changed. Confirm only in the disposable profile. A scan or
changed file must block the current plan and require a fresh preview.

Opt in separately to let SOE clean a limited batch while idle. Turning that
setting on must not start an immediate cleanup. Turn it off to stop future
passes. This setting is independent of automatic uploading.

## Scan and edit performance

Use the same recently eligible source set and the same local sample videos before
and after. Record the build and machine. Separate the first run (including model
startup) from a warm repeat. Do not compare a new multi-hour source against an
already-downloaded 20-second clip.

- Discovery: record elapsed time to the first candidates, queries that ran, and
  the number of unique eligible sources. Verify that freshness and missing-date
  filters still behave the same.
- Processing: record download, transcription, visual review, and export times
  separately where they are available. Include time to the first playable export.
- Cancellation: cancel once during discovery and again during processing, then
  start another scan without restarting. Note the actual cancellation time and
  whether independent Live Monitor work continued.
- Quality: repeat the creator-reaction pair above. A faster run that misses the
  genuine reaction or accepts gameplay dialogue without creator evidence fails.

Label benchmark results by source and platform. Local process-count reductions
are useful evidence but are not a measured Windows or macOS speedup.

## Report test results

Include the OS and architecture, SOE build tag, scan diagnostics, live-monitor diagnostics, and the exact action that failed. Do not send OAuth JSON, API keys, tokens, or the full SOE review_data folder.