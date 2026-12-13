# Compare local creator-reaction models

This development tool compares model outputs on the same labeled evidence. It
does not change the app's model, pick clips for export, publish, install models,
or connect to a hosted model. It compares a common attribution prompt, **not**
the production ranking, facecam detection, or render pipeline.

1. Use only owned or permissioned footage. Create one PNG/JPEG contact sheet
   per evaluation window, with the sampled time under each frame. Do not include
   ground-truth labels, creator identifiers, or personal data in the images or
   transcripts. Include enough frames to see the webcam during the speech.
2. Save a JSON manifest beside the storyboards, similar to this example
   (replace the example filenames with your own files):

```json
{
  "rights_cleared": true,
  "fixtures": [
    {"id": "window-a", "start_seconds": 10, "end_seconds": 28,
     "storyboard": "a.jpg", "transcript": "No way!", "label": "creator"},
    {"id": "window-b", "start_seconds": 34, "end_seconds": 51,
     "storyboard": "b.jpg", "transcript": "No way!", "label": "game",
     "hard_negative": true}
  ]
}
```

Choose `creator` for a verified spoken streamer reaction, `game` for gameplay
or game dialogue without a qualifying streamer reaction, and `unknown` when
attribution is not clear. The hard-negative flag defaults to true for game
examples; set it false for ordinary controls. The harness rejects identical
storyboard bytes; separately deduplicate overlapping windows, reposts, and
near-identical footage, and hold out whole creators/streams when tuning.
Freeze human labels before viewing predictions.

3. Start your own local [Ollama](https://docs.ollama.com/faq#how-do-i-disable-cloud-features)
   with cloud features disabled. Inspect your installed models with
   `ollama list`. Supply the exact installed tag for a vision challenger
   such as `gemma3:4b` (variant requirements and terms differ by model):

```sh
python scripts/evaluate_reaction_models.py fixtures/manifest.json --challenger gemma3:4b > comparison.json
```

The baseline is `qwen3.5:9b` unless overridden with `--baseline`. Models
must exist in local tags, have different digests, and advertise vision with no
remote host/model. Requests go only to IPv4 loopback, without redirects, and
the models are evaluated in separate serial batches, then unloaded. Use an idle
local Ollama instance: the unload affects the evaluated model's residency.
Neither model sees human labels or the other's response.

Review hard-negative false accepts alongside the number of valid hard-negative
verdicts, positive recall (failed calls count as misses), model disagreements,
unknown verdicts, and elapsed time. Exit 1 means results are incomplete and not
comparable for promotion; exit 2 means setup/manifest validation failed. Do
not use a toy or incomplete run to claim improved real-clips performance.
The local JSON includes model evidence and fixture IDs, so review it before sharing.
