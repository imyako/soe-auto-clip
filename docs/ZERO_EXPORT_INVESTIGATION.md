# Why a scan can find sources and export nothing

A Windows package smoke test checks that the app can start and its tools are
available. It does not establish that a provider returns complete metadata or
that a real source contains a correctly attributable creator reaction.

## A packaged Windows scan: 96 found, zero exports

- Five YouTube searches returned 50 entries. All 50 stopped at the length
  check, before the date, title, archive, download or editing steps. The earlier
  check combined unavailable lengths and known lengths outside 8 seconds to
  20 minutes.
- One controlled, metadata-only sample using the same bundled executable and
  search flavor returned five dated entries. Four were missing lengths and the
  fifth was longer than 20 minutes. A later sample returned five dated entries
  without lengths and an upstream access warning. Extra probes were not made
  after that warning. Neither observation means the alternative extractor can
  recover every missing runtime.
- Twitch inspected 12 existing cached videos. Eleven stopped in the early
  speech path and one was rejected by visual review as lacking a verified
  creator camera. Zero downloads meant no **new** downloads, not that the
  editor had done nothing. No playable export was registered or found.
- After one confirmed cuBLAS load failure, the same scan used CPU Whisper
  without repeating the failing GPU probe. Transcription still succeeded in
  reaching the editor. The runtime problem can affect speed, but fixing it
  alone does not make those clips genuine reactions.

## Changes worth making

1. **YouTube: distinguish missing lengths from unsuitable lengths.** One
   bounded metadata-only pass can recheck promising dated GTA VI candidates
   when there is no access warning. Never treat an unknown runtime as permission
   to download. Keep the same age, content, duration and live-status checks. On
   an explicit sign-in/challenge/rate response, stop further attempts and show
   the limitation directly. The path makes no account or paid-API requirement.
   [The yt-dlp options](https://github.com/yt-dlp/yt-dlp#verbosity-and-simulation-options)
   distinguish asking for metadata from downloading playable media.
2. **Twitch: retain strict creator attribution but test another beat.** A
   static first qualifying phrase is not proof the person is silent throughout
   a clip. Check at most three separate timed short beats for independently
   verified facecam and local visual motion before using one existing local
   model call for the first corroborated beat. Keep the two-call scan budget.
   If the model declines that beat, end the recheck. An eligible recheck export
   remains review-only. Record outcomes such as missing timed speech, camera
   not verified and model declined as counts, not transcripts or video frames.
3. **Do not add another model to hide the first failure.**
   [Faster-Whisper](https://github.com/SYSTRAN/faster-whisper#word-level-timestamps)
   already reports word start and end times. [TalkNet](https://arxiv.org/abs/2107.06592)
   is a useful active-speaker research baseline if real samples show our motion
   check is the blocker. Its research results are not evidence for small,
   changing gameplay insets, or a reason to ship new weights now.
4. **Use official provider APIs where a user has configured them.**
   [YouTube videos.list](https://developers.google.com/youtube/data/reference/rest/v3/videos/list)
   can return authoritative
   [runtime metadata](https://developers.google.com/youtube/data/reference/rest/v3/videos#contentDetails.duration)
   under [a registered project and quota](https://developers.google.com/youtube/data/getting-started).
   This is a possible opt-in metadata source if needed; it does not grant
   permission to copy or publish media. [Twitch Get Clips](https://dev.twitch.tv/docs/api/reference/clips/#get-clips)
   provides clip duration and IDs, not proof of who is in frame or speaking.
   Neither is a new dependency or a reason to require a paid service.

## Verification and remaining uncertainty

Fixture tests should separate unavailable runtime, actually overlong or
ongoing media, access warnings with partially populated search results, and a
genuine short. An access warning must not trigger duplicate retries. A
short-reaction regression should show a silent first timed beat, a later
matching beat and a real decoded captioned MP4. A static creator face alongside
game dialogue must still produce no reaction clip.

Synthetic footage and controlled speech and model outputs prove routing,
cancellation, policy boundaries and actual rendering. They do not prove any of
the 11 prior Twitch rejects contained genuine reactions. Score this change on
the next separately authorized Windows run by verified playable output, time
to first export and the reason each source stopped. No autoplay, automatic
upload, automatic cleanup or model download needs to be enabled to test it.
