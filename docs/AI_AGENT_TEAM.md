# SOE AI Agent Team

## Product decision

SOE uses a local-first, deterministic multi-agent workflow. The roles are deliberately narrow and have versioned skills. Python controls the order of execution, input/output contracts, cancellation, evidence validation, consensus, and export gating. Models do not have permission to publish, change source files, or bypass review.

## Agent roster

| Agent | Runtime | Responsibility | Required |
|---|---|---|---|
| Speech evidence | Faster-Whisper small + SOE reaction-language scorer | Timestamped speech and explicit reaction phrases | Yes |
| Primary reaction editor | Ollama qwen3.5:9b | Visual reaction decision and editorial scorecard | Yes |
| Independent visual verifier | Ollama qwen3-vl:4b | Separate facecam identity and visible reaction check | Yes |
| Disagreement judge | Ollama gemma4:e2b | Third independent review when required agents disagree or are uncertain | Optional |

The primary and verifier run sequentially to keep peak memory use bounded. Models are requested with keep_alive 0, so Ollama can release model memory between roles. The third judge is only called for contested candidates. A candidate passes only when the transcript gate passes and two visual reviewers independently support a visible creator reaction. If only two reviewers are installed and disagree, SOE rejects the candidate.

## Skills

- speech-reaction-analyst.md: transcript evidence, reaction phrases, and speaker ambiguity.
- primary-reaction-editor.md: editorial value with hard creator-reaction requirements.
- independent-visual-verifier.md: adversarial facecam and reaction verification.
- disagreement-adjudicator.md: independent dispute resolution.
- technical-export-qa.md: media integrity and caption/audio validation.
- agent-learning.md: feedback evidence, agent metrics, and safe learning behavior.

The original SOE discovery, clipping, captioning, editing, rights, and publishing skills remain in place.

## Local model catalog

The currently recommended Balanced profile uses:

- qwen3.5:9b (published size approximately 6.6–7.6 GB; Text + Image).
- qwen3-vl:4b (published size approximately 3.3 GB; Text + Image; requires Ollama 0.12.7 or later).

The optional maximum-verification judge is gemma4:e2b (published size approximately 4.6–7.5 GB; Text + Image). Optional higher-capacity alternatives include qwen3-vl:8b, qwen3.5:4b, and gemma4:12b. Exact on-disk size depends on tag and quantization. A model's library label alone is not proof of compatibility: SOE must run structured-output and storyboard smoke tests before marking any alternate as validated.

Only the two required models are included in the Balanced setup. The optional judge is downloaded only after the user explicitly selects an expanded verification setup. SOE does not download several optional models without permission.

## Structured review contract

Each model returns a rankings array with exactly one row per candidate ID. Fields include keep, visual_category, and visual_confidence; facecam_visible and creator_reaction_visible; visual_reason and general reason; and a complete nine-dimension editorial breakdown.

Responses are parsed and checked against known IDs, finite confidence values, boolean evidence flags, and bounded score dimensions. Missing or malformed responses fail closed. The primary's editorial score is used for ranking only after the cross-agent acceptance gate passes.

## Learning model

SOE does not claim to update the neural weights of bundled or downloaded models. Whisper and Ollama models are not silently fine-tuned. Instead, each agent learns through:
- local retrieval of creator-labelled Keep/Reject examples;
- per-agent/per-model true-positive, false-positive, true-negative, and false-negative metrics;
- cautious confidence calibration after enough labelled examples;
- tested and versioned skill instructions;
- bounded, reversible local learning snapshots.

A clip's scan exposure is never a label. Creator feedback is idempotent, can be corrected, and replaces the earlier contribution. YouTube analytics remains a separate evidence source and is not treated as a direct training label unless the outcome is correctly linked to a particular clip.

## Why a native orchestrator

SOE's workflow is compact and predictable: inspect source → transcribe → candidate detection → primary review → independent review → conditional judge → deterministic facecam verification → edit → technical QA → creator review. A small typed Python orchestrator gives tighter control over cancellation, local-only model calls, Windows/macOS packaging, and failure gates than adding a general agent framework at this stage. The design borrows the modular generator/destination separation pattern from L422Y/AutoPostBot, not its code. That repository is CC BY-NC 4.0, so no code has been copied.

## Research references

- Ollama model library: https://ollama.com/library/qwen3.5
- Qwen3-VL model library: https://ollama.com/library/qwen3-vl
- Gemma 4 model library: https://ollama.com/library/gemma4
- Ollama vision and chat API: https://github.com/ollama/ollama/blob/main/docs/api.md
- Ollama structured outputs: https://github.com/ollama/ollama/blob/main/docs/capabilities/structured-outputs.mdx
- Pydantic AI multi-agent patterns: https://ai.pydantic.dev/multi-agent-applications/
- LangGraph persistence/checkpoint patterns: https://docs.langchain.com/oss/python/langgraph/persistence

Research checked 11 December 2026. Model names, tags, sizes, and API behavior should be revalidated on release because the Ollama library changes.
