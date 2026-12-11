# SOE Publishing, Editing, and Audience Research

**Research baseline:** 10 December 2026. This is a living design reference; platform behavior and APIs change, so re-check official documentation before adding platform-specific automation.

## Findings translated into SOE behavior

### Viewer response beats metadata tricks
YouTube describes recommendation performance through appeal, engagement, and satisfaction. Its creator guidance emphasizes a truthful title/thumbnail, a hook that delivers its promise, sustained storytelling, and retention data. SOE scores the first seconds, context, build, payoff, pacing, and integrity rather than treating keyword density as a growth strategy. [Recommendation performance](https://support.google.com/youtube/answer/16559650) · [Title and thumbnail guidance](https://support.google.com/youtube/answer/12340300)

YouTube notes that tags play a minimal role except for common misspellings; title, thumbnail, and description are more important. SOE generates a concise tag set for synonyms and misspellings, not a keyword dump. [YouTube tags guidance](https://support.google.com/youtube/answer/146402)

### Shorts performance data
YouTube Studio exposes metrics including engaged views, stayed-to-watch, average view duration, average percentage viewed, and audience retention. SOE stores reporting windows and uses them only when data is available and mature; missing metrics remain unknown. [YouTube Shorts metrics](https://support.google.com/youtube/answer/12220281)

### Search and trend research
TikTok Creator Search Insights surfaces popular search topics and content gaps; TikTok Creative Center's Trends area provides hashtag trends and related video/audience information. SOE's Trend Analyzer combines independent creator coverage, topic recurrence, recent upload evidence, and observable velocity rather than calling one popular upload a trend. [Creator Search Insights](https://newsroom.tiktok.com/creator-search-insights?lang=en) · [Creative Center Trends](https://ads.tiktok.com/resources/help/article/how-to-use-trends) · [TikTok recommendation factors](https://support.tiktok.com/en/using-tiktok/exploring-videos/how-tiktok-recommends-content)

### Editing workflow research
Adobe Premiere's current AI Assistant and text-based editing workflows highlight transcript-led assembly, media organization, first cuts, captions, reframing, effects, and finishing. CapCut Desktop Auto Captions provides speech-to-text generation and manual correction. DaVinci Resolve 21.1 adds AI-assisted media organization/search, assistant-driven repetitive tasks, and richer keyframe, graphics, and Fairlight workflows. SOE adopts portable principles: transcript navigation, evidence-led selection, precise captions, repeatable audio finishing, safe reframing, render validation, and editable sidecars. [Premiere AI Assistant](https://helpx.adobe.com/premiere/desktop/premiere-ai-assistant/assistant-faq.html) · [Premiere text-based editing](https://helpx.adobe.com/premiere/desktop/edit-projects/edit-video-using-text-based-editing/overview-of-text-based-editing.html) · [CapCut Auto Captions](https://www.capcut.com/help/how-to-recognise-subtitles) · [DaVinci Resolve 21.1](https://www.blackmagicdesign.com/media/partial/release/20260908-03)

### Originality and rights are product requirements
YouTube's reused-content policy considers whether repurposed work adds significant original commentary, substantive modification, or educational/entertainment value. An October 1, 2026 Shorts update reiterates prioritizing original content and reducing distribution for reuploads without meaningful additions. SOE distinguishes discovery from reuse permission, holds third-party sources for rights confirmation, and requires final editorial approval before upload. [Reused content policy](https://support.google.com/youtube/answer/1311392) · [Original Shorts update](https://support.google.com/youtube/blog/470890423)

### API and quota constraints
The YouTube Data API supports video search, uploads, channel and metadata operations, but API quota is finite: default projects have dedicated daily limits for search and video uploads, and methods may have separate quota buckets. Caption tracks require a timed upload through the captions.insert method. SOE keeps the upload API official, uploads SRT captions as an optional track, and should expose quota-aware diagnostics rather than retrying blindly. [Data API overview and quota](https://developers.google.com/youtube/data/getting-started) · [Caption upload](https://developers.google.com/youtube/data/reference/rest/v3/captions/insert)

## Implemented skill map

| Skill | Runtime role |
|---|---|
| Discovery Scout | Recent/relevance query portfolio, deduplication, source diversity |
| Story and Moment Editor | Editorial rubric and evidence-backed candidate selection |
| Short-form Video Editor | Vertical reframing, pacing, output QA standards |
| Caption Designer | Timed word groups, SRT sidecars, caption QA |
| Audio Finishing | Speech-aware music and audio validation guidance |
| Metadata Packager | Clip-specific title, description, tags, hashtags and QA |
| Audience Growth Analyst | Mature metric cohorts and controlled experiments |
| Trend Analyzer | Source-diverse clusters with confidence levels |
| Rights and Publishing QA | Rights check and final approval gate |
| Performance Learning | Separates exposure from creator preference and outcome data |
| Platform Research and Publishing Strategist | Official-source research and platform-specific packaging |

## Current SOE capabilities and known limits

- The app bundles and loads these skills at runtime, uses editing skills in the local AI editorial prompt, records scan observations, generates a metadata package, and exports SRT sidecars.
- Scan observations are exposure data, not positive labels. Only Keep/Reject decisions change creator preferences; mature authorized channel analytics can contribute separately.
- Trend confidence is an evidence-breadth label, not a viral prediction. It is currently based on the collected source feed; direct authenticated TikTok/Instagram analytics are not yet connected.
- The editor still uses FFmpeg/FFprobe, Whisper, transcript scoring, scene-change and audio-energy signals. It does not yet have full visual scene understanding or a professional multi-track NLE timeline. Generated metadata is a draft and needs creator review.
- Third-party clips remain held until usage rights and final edit approval are explicitly confirmed. Public availability or attribution alone is not permission.

## Optional Upload-Post adapter

SOE treats Upload-Post as an optional distribution provider; the local clip library, approvals, and publishing queue remain the source of truth. The API key is saved using the operating-system credential vault (macOS Keychain or Windows Credential Manager through `keyring`). The plain settings JSON contains only the enabled flag, target profile, and platform list.

Before media upload, SOE persists a deterministic request ID, `external_id` (the SOE clip ID), and a separate `Idempotency-Key`. These identifiers serve different purposes: `external_id` correlates Upload-Post activity with the local clip, while the idempotency header prevents duplicate upload creation on retries. Video uploads are asynchronous; SOE records the request/job ID and exposes explicit status reconciliation. A lost response enters an `uncertain` state instead of triggering a fresh post blindly. Scheduled jobs use the provider's job ID when polling.

SOE never silently enables multi-platform posting. A creator must configure the provider, select platforms, confirm rights, and approve the finished edit in the publishing review queue. Account plans, connected-platform availability, and platform-specific restrictions remain controlled by Upload-Post and the account owner.

## Live transcription

The Twitch live monitor now runs a separate local Faster-Whisper `base` / CPU-int8 worker over short rolling PCM windows. High-signal reaction phrases can join audio-level and public-chat spikes as evidence for a candidate moment. Transcription runs away from the capture thread; if the model is unavailable or a speech window fails, live capture continues and exposes the transcription error in the dashboard. This first version is speech-signal-assisted highlight detection, not a full semantic LLM interpretation of every live second.
