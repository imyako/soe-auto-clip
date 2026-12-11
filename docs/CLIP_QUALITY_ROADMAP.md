# SOE reaction quality and performance plan

## The product test

SOE should ship a short that captures a real creator reacting to an event, with
enough setup and payoff to make sense in vertical format. A related game scene,
loud audio, or a facecam in the corner is not sufficient. A silent creator over
excited game dialogue is the key regression case. If the verifier is unavailable,
the scan must explain that fact before it spends time on unusable work.

## What to reuse

| Project | Evidence in source | SOE decision |
| --- | --- | --- |
| [PeakSnip](https://github.com/ahmadtahir1399/peaksnip/tree/f0a5f81b96fe93fad073bd55515bd5d32a357f82) | [One media probe](https://github.com/ahmadtahir1399/peaksnip/blob/f0a5f81b96fe93fad073bd55515bd5d32a357f82/studio/media.py#L315-L329), [warm ASR worker](https://github.com/ahmadtahir1399/peaksnip/blob/f0a5f81b96fe93fad073bd55515bd5d32a357f82/studio/asr_worker.py#L77-L86) and a rolling live buffer. | Reuse the MIT media probe with its notice. Keep SOE's own local worker, cancellation, and separate Live Monitor. |
| [OpenShorts](https://github.com/mutonby/openshorts/tree/8779f2e6dd15e7ded49e63a41e964977025a3cd8) | [Timed mouth motion and audio energy](https://github.com/mutonby/openshorts/blob/8779f2e6dd15e7ded49e63a41e964977025a3cd8/active_speaker.py), [encoder probe and fallback](https://github.com/mutonby/openshorts/blob/8779f2e6dd15e7ded49e63a41e964977025a3cd8/ffmpeg_utils.py#L182-L282), and [model reuse](https://github.com/mutonby/openshorts/blob/8779f2e6dd15e7ded49e63a41e964977025a3cd8/transcribe_backends.py#L317-L341) in its core. | Evaluate the MIT primitives on shortlisted windows. Don't assume its two-visible-speaker rule maps to a webcam over game footage. Don't copy the separately licensed cloud implementation. |
| [Reelsaw](https://github.com/osbytes/reelsaw/tree/d8d7d23c6c6136e6e9ee1b516c8c2751156393e2/apps/server/src/pipeline) | Separate pipeline jobs and time estimates. | Use the design idea for stage timings/checkpoints and a source-fair queue; do not import the AGPL pipeline code into SOE. |
| [AutoPostBot](https://github.com/L422Y/AutoPostBot/tree/09f29b193ce9c9ff01cddb8be06e65ec1969d130) and [AutoSocial](https://github.com/Katzca/AutoSocial/tree/6deb560ee58ea1e6a040e1ee8e6ca269bd1576b5) | Decoupled publishing destinations and account-specific queues. | Keep this out of the clip-selection hot path. Do not copy noncommercial AutoPostBot code. Use the existing authorized publishing adapters. |

Check the license at the exact source revision and include its notice for code
that is actually adapted. A research comparison is not an assertion that SOE
ships the upstream project.

## Queue and progress

The five current YouTube queries each have their own cap. At that cap they can
consume roughly 175 seconds before a download, and the legacy worker starts
Twitch after the YouTube editing loop. That explains why an advancing worker
can look stalled. It does not establish the cause of any one device's failure.

Measure a total discovery budget and let each provider contribute a bounded
shortlist before editing dominates the queue. Show distinct phases, elapsed time,
and the last completed step. Surface each final clip in Studio as soon as it
passes full decode and export checks. For resumable transcription use a local
checkpoint keyed by audio fingerprint, model, options, offset, and schema version;
never reuse partial or invalid output. Only keep local metadata needed for the
project, and clear old entries with an explicit retention policy.

## Rust: use it for measured hot paths

Rust already handles indexed media, PCM analysis, and candidate scoring.
Replacing the Python coordinator doesn't replace yt-dlp networking, FFmpeg
encoding, CTranslate2 inference, OpenCV decoding, or the Ollama process.
A synthetic reference measurement put 50 Python fallback candidate scores at
about 1 ms on the cloud test host. Those milliseconds are not the minutes seen
when discovering, downloading, and transcribing real sources.

Measure search, download, cold and warm Whisper load/inference, scene/evidence
sampling, Ollama request, encode, and full decode QA separately. Prefer avoiding
redundant network requests, media probes, model loads, and work on candidates
that have already failed. Test Apple VideoToolbox and a cached encoder-capability
probe against software x264 on the same media before switching defaults. Consider
a Rust change when that exact Python stage is a material share of warm wall time,
and verify the bundled native path is being used on Windows and Apple Silicon.

## Models: different evidence before more weights

- Keep Faster-Whisper for words and timestamps. Speech detection does not identify
  whose speech it is. Keep Qwen3.5 9B as the local baseline, not an accuracy claim.
- Use a separate creator microphone track when it is legitimately available.
  Otherwise examine synchronized webcam mouth motion and audio in short
  windows around candidate phrases. For uncertain, off-screen, overlapping, or
  unsynchronized speech, abstain rather than label it as the creator.
- Run the first challenger in observe-only mode. It receives timestamps and
  evidence, not the primary model's verdict. Start with low-cost motion/audio
  primitives; [TalkNet-ASD](https://github.com/TaoRuijie/TalkNet-ASD) is a temporal
  active-speaker benchmark candidate, subject to verifying checkpoint rights,
  runtime, and gameplay-domain accuracy.
- A smaller [Qwen3.5](https://ollama.com/library/qwen3.5) option can be a hardware
  fallback; an independent family such as [Gemma 3](https://ollama.com/library/gemma3)
  is a comparator, not a default second download. Disk size does not establish
  RAM/VRAM requirements. Benchmark on the actual target machine; do not silently
  download models or send footage to a cloud provider.
- Keep creator attribution separate from the Keep/Reject learning score.
  Explicit preferences tune style and prioritization, not the ground truth
  of who spoke.

## Acceptance before changing export decisions

Build a rights-cleared set with sources and creators held out, deduping reposts
and overlapping time windows. Proposed holdout: 40 spoken creator reactions,
60 hard negatives (including silent facecam over game dialogue), and 20
ambiguous examples. Use two reviewers for speaker and reaction timestamps,
adjudicate disagreements, and keep labels independent of the model outputs.

Compare the current baseline with observe-only temporal evidence. Record false
accepts, misses, abstentions, timestamp error, p50/p95 latency, and peak memory.
A proposed first gate is no auto-exports on 60 hard negatives, finding at least
36 of 40 positives without regressing baseline recall, median marker error
at most 0.75 seconds, and no material cancellation regression. These are test
targets, not observed accuracy. Zero false accepts on a small set does not prove
performance on new streamers.

For a preview, run startup, scan/Cancel/rescan, exact marker seek and swipe,
and the [creator-reaction release check](TESTING_BUILD.md) on both platforms.
Report controlled and real-world runs separately; don't call an installer proof
that attribution works on real mixed audio.
