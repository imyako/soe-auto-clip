# Local reaction editing research

SOE should be judged by playable, correctly attributed reaction exports, not by
how many videos it finds or downloads. This plan keeps speech, image review and
rendering on the computer. It does not require a paid API or a new model.

## Priorities

1. **Verify one shot before cutting a montage.** A webcam can move when an
   editor cuts between creators. A camera found in one shot is not evidence for
   the next one. The proposed fallback tries a bounded shorter shot with a new
   speech and visual check, a separately verified camera, and the same export
   checks. Use the packaged FFmpeg binary for cut detection if no existing
   shot boundaries are available.
2. **Review a narrowly qualified short before rejecting it outright.** Phrases
   are clues, not proof. A candidate with real timed speech and a separate
   creator camera can receive at most a small number of extra local reviews.
   Silence, ordinary character dialogue, an unverified camera, or a request
   that isn't local must not trigger this path or an automatic upload.
3. **Make the reason inspectable.** Show the exact checked time window and a
   handful of the frames the camera verifier already decoded. Keep those
   images in the app. Copy a text-only report only when the user asks.
4. **Improve speed after establishing a quality baseline.** Keep the speech
   worker cancellable. Measure CPU cold start, repeated warm work and time to
   first playable edit. Verify optional GPU readiness from an actual local
   speech decode, not detection of a GPU or a file name.

## Upstream code worth using

| Source | Reusable detail | What not to copy |
|---|---|---|
| [OpenShorts shot-loop](https://github.com/mutonby/openshorts/blob/8779f2e6dd15e7ded49e63a41e964977025a3cd8/reframe_v2.py#L350-L409) | Reset tracking at real cuts. Avoid running a per-frame track for already stable split layouts. | Do not treat the highest-scoring visible face as the reacting creator. |
| [OpenShorts word snapping](https://github.com/mutonby/openshorts/blob/8779f2e6dd15e7ded49e63a41e964977025a3cd8/clip_selection.py#L457-L519) and [PeakSnip sentence boundaries](https://github.com/ahmadtahir1399/peaksnip/blob/f0a5f81b96fe93fad073bd55515bd5d32a357f82/studio/brain.py#L190-L226) | Pure timestamp code can move the first and last cut away from the middle of a spoken word. Test against the exact final interval and keep setup and payoff. | Do not reuse a previous verdict after changing the time range, or import a remote model caller to move timestamps. |
| [PySceneDetect detector reference](https://github.com/Breakthrough/PySceneDetect/blob/main/website/pages/api.md) and [FFmpeg selection filter](https://ffmpeg.org/ffmpeg-filters.html#select_002c-aselect) | Score changes between frames to find possible shot boundaries. SOE can first use bundled FFmpeg on a short candidate rather than add a dependency. | A new scene does not prove a reaction or establish speaker identity. |
| [ClipsAI scene/speaker merge](https://github.com/ClipsAI/clipsai/blob/8e73c8adc112c745b84ec240f11a91457bfd3141/clipsai/resize/resize.py#L72-L97) | Useful as an architecture comparison, not a component we need to ship. | This route requires gated diarization assets. Do not import its pipeline, fall back to the most-visible face, or require another model download. |
| [Faster-Whisper batching](https://github.com/SYSTRAN/faster-whisper/blob/65882eee9f5cdbeeb2d877f1131d48cf241b327d/faster_whisper/transcribe.py#L565-L596) and [Subtitle Edit's loader diagnostics](https://github.com/SubtitleEdit/subtitleedit/blob/ace3ae5999a13bc1a6dfa1c4fd98086b35b0f87d/src/ui/Logic/NativeExitCodeHelper.cs#L15-L38) | Benchmark bounded local batches and a reusable model inside a cancellable owned process. Report an unavailable CUDA runtime separately from a successful CPU fallback. | Do not copy DLLs from unverified sites or bundle a large driver/runtime download in the standard installer. |

## Source and license boundary

These references informed the design; the new SOE fallback uses SOE's existing
FFmpeg and local model paths. No third-party code or model weight is copied here.
[OpenShorts core](https://github.com/mutonby/openshorts/blob/8779f2e6dd15e7ded49e63a41e964977025a3cd8/LICENSE)
is MIT, with [separate cloud terms](https://github.com/mutonby/openshorts/blob/8779f2e6dd15e7ded49e63a41e964977025a3cd8/NOTICE).
[PeakSnip](https://github.com/ahmadtahir1399/peaksnip/blob/f0a5f81b96fe93fad073bd55515bd5d32a357f82/LICENSE)
and [ClipsAI](https://github.com/ClipsAI/clipsai/blob/8e73c8adc112c745b84ec240f11a91457bfd3141/LICENSE)
are MIT at the cited commits. If a small compatible function is imported later,
preserve its notice and verify its specific file and dependencies. Do not treat
an upstream code license as permission to redistribute vendor DLLs or weights.

## Pass conditions

- Test an authorized fixed side camera, a changing-layout montage shot, plain
  gameplay, and a silent visible creator during in-game dialogue.
- A positive must produce a playable verified clip with a stable crop and
  timed captions. Neither negative should become a creator-reaction export.
- Empty scans, unavailable models, cancellation and decode failure are
  different cases; only a conclusive reviewed result is eligible for cleanup.
- Report time to the first correct export and Cancel-to-idle. Count verified
  exports, not model scores, downloads or speculative candidates.
- Keep the device and provider configuration fixed across comparisons. A
  scripted model or synthetic camera fixture verifies processing behavior, not
  real source attribution. Test packaged behavior before claiming it for real
  videos.
