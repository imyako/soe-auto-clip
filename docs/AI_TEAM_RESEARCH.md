# SOE AI team — research, implementation and release gates

A YaKo product. This is a staged implementation, not a claim that every proposed agent is already a separate neural network.

## References and what SOE adopts

- [AutoPostBot](https://github.com/L422Y/AutoPostBot): reviewed generator/destination interfaces, confirmation and scheduling. SOE adopts separation and durable receipts, not browser-password login or random posting. The reference declares CC BY-NC 4.0; no source code copied.
- [Upload-Post](https://docs.upload-post.com/api/upload-status/): asynchronous per-platform status and reconciliation; preserve same-key retry for uncertain submissions. A future platform ledger must distinguish failed, accepted and published results.
- [Ollama Qwen 3.5](https://ollama.com/library/qwen3.5) and [Gemma 3](https://ollama.com/library/gemma3): local text/image models; optional Gemma 3 4B second reviewer. Qwen remains the default primary. Distinct models are loaded sequentially to reduce VRAM pressure, not guaranteed to fit on every computer.
- [LangGraph multi-agent patterns](https://docs.langchain.com/oss/python/learn): staged workflows, specialist context and evaluator patterns. SOE uses its existing cancellable Python coordinator rather than adding a large agent framework.
- [drkostas](https://github.com/drkostas): profile presentation reference, not a code dependency.

## Runtime ownership and skills

| Stage | Current / proposed | Skills |
|---|---|---|
| Discovery and trend | Existing search, metadata filters and local ranking | discovery, trend-analyzer |
| Speech/audio | Existing Faster-Whisper, audio analysis and reaction phrase scoring | clip-selection, audio-finishing |
| Vision and story | Existing Qwen multimodal editorial rubric | clip-selection, short-form-editor |
| Blind second opinion | New local model review; veto only, independent prompt, model identity | independent-reaction-verification |
| Final edit/QA | Existing deterministic FFmpeg/Rust operations and QA | short-form-editor, captions, audio-finishing |
| Metadata and delivery | Existing metadata and authorization/rights gates | metadata-packager, rights-and-publishing, research-and-publishing |
| Learning | Local preference history and model-attributed creator agreement | performance-learning, audience-growth |

## Learning and quality gates

Keep/Reject is a subjective final-output label, not a validated ground-truth label for every agent. A reviewer is counted as aligned only when its stored approval matches the creator's final Keep/Reject; disagreement is recorded separately. This is preference alignment, not ground truth or model accuracy. Record one replaceable choice per clip, model and role, then share bounded structured style history across both reviewers. Existing snapshots include these records. Scan exposure and model agreement are not ground truth. No model weight updates or automatic skill rewrites. Hard visual, speech, facecam, rights and technical gates remain mandatory. Before increasing automation, benchmark against licensed/owned held-out examples grouped by source video/creator: real reactions, ordinary gameplay, cutscenes, misleading audio and no-facecam cases. Measure precision, recall, false positives, latency, cancellation and memory. Collect independent labels for rejected candidates too; creator feedback on exported clips alone cannot measure recall.

## Next priorities (not implemented by this PR)

- In-app model manager (install/verify/switch/remove with explicit consent, hardware-aware profiles and progress).
- Independent audio/speaker and context specialists, a third-model adjudicator, bounded retry and targeted re-review of disagreements; use a held-out evaluation before promoting new decisions.
- Per-agent event logs and full calibration, post-render quality learning, isolated evaluation and reversible skill versions.
- Split large dashboard/backend modules, platform-specific durable publishing ledger, prevent switching publisher mid-flight and duplicate native upload retries.
- Physical Windows and Apple Silicon tests with actual models, actual source video, cancellation, startup, review UX and offline behavior. Compare live app to approved UI render; CI smoke tests do not prove visual fidelity.
