use std::env;
use std::ffi::OsStr;
use std::fs;
use std::path::{Path, PathBuf};
use std::time::UNIX_EPOCH;
use std::process::Command;
use std::io::{self, Read};
use serde_json::{json, Value};

#[derive(Debug)]
struct MediaFile {
    path: PathBuf,
    size_bytes: u64,
    modified_ns: u128,
}

fn scan_media_files(directory: &Path, extensions: &[String]) -> Result<Vec<MediaFile>, String> {
    let entries = fs::read_dir(directory)
        .map_err(|error| format!("cannot read {}: {error}", directory.display()))?;
    let mut files = Vec::new();

    for entry in entries {
        let entry = match entry { Ok(value) => value, Err(_) => continue };
        let file_type = match entry.file_type() { Ok(value) => value, Err(_) => continue };
        if !file_type.is_file() { continue; }

        let path = entry.path();
        let extension = path.extension().and_then(OsStr::to_str)
            .unwrap_or_default().to_ascii_lowercase();
        if !extensions.iter().any(|allowed| allowed == &extension) { continue; }

        let metadata = match entry.metadata() { Ok(value) => value, Err(_) => continue };
        let modified_ns = metadata.modified().ok()
            .and_then(|value| value.duration_since(UNIX_EPOCH).ok())
            .map(|value| value.as_nanos()).unwrap_or(0);

        files.push(MediaFile { path, size_bytes: metadata.len(), modified_ns });
    }

    files.sort_by(|left, right| left.modified_ns.cmp(&right.modified_ns)
        .then_with(|| left.path.cmp(&right.path)));
    Ok(files)
}

fn escape_json(value: &str) -> String {
    let mut escaped = String::with_capacity(value.len() + 8);
    for character in value.chars() {
        match character {
            '"' => escaped.push_str("\\\""),
            '\\' => escaped.push_str("\\\\"),
            '\n' => escaped.push_str("\\n"),
            '\r' => escaped.push_str("\\r"),
            '\t' => escaped.push_str("\\t"),
            value if value <= '\u{001f}' => escaped.push_str(&format!("\\u{:04x}", value as u32)),
            value => escaped.push(value),
        }
    }
    escaped
}

fn print_files(files: &[MediaFile]) {
    let rows = files.iter().map(|file| {
        let path = escape_json(&file.path.to_string_lossy());
        format!("{{\"path\":\"{}\",\"size_bytes\":{},\"modified_ns\":{}}}",
            path, file.size_bytes, file.modified_ns)
    }).collect::<Vec<_>>().join(",");
    println!("[{}]", rows);
}


fn probe_media(path: &Path) -> Result<String, String> {
    if !path.is_file() {
        return Err(format!("media file does not exist: {}", path.display()));
    }
    let output = Command::new("ffprobe")
        .args([
            "-v", "error",
            "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height,sample_rate,channels",
            "-of", "json",
        ])
        .arg(path)
        .output()
        .map_err(|error| format!("could not start ffprobe: {error}"))?;
    if !output.status.success() {
        return Err(format!(
            "ffprobe failed for {}: {}",
            path.display(),
            String::from_utf8_lossy(&output.stderr).trim()
        ));
    }
    String::from_utf8(output.stdout)
        .map_err(|error| format!("ffprobe returned non-UTF-8 JSON: {error}"))
}


fn score_transcript_candidate(candidate: &Value) -> Value {
    const HOOK_TERMS: &[&str] = &[
        "wait", "what", "bro", "look", "listen", "no way", "oh my god",
        "are you serious", "that's crazy", "thats crazy", "insane",
        "unbelievable", "i can't believe", "you won't believe", "watch this",
        "how did", "why did", "secret", "finally", "never", "every time",
        "actually", "caught", "exposed", "failed", "clutch", "craziest", "wild",
    ];
    const PAYOFF_TERMS: &[&str] = &[
        "because", "but then", "until", "turns out", "so i", "and then",
        "the reason", "that's why", "thats why", "it worked", "he said",
        "she said", "i realized", "we found", "and suddenly",
    ];

    let id = candidate.get("id").and_then(Value::as_u64).unwrap_or(0);
    let transcript = candidate.get("transcript").and_then(Value::as_str).unwrap_or("");
    let lower = transcript.split_whitespace().collect::<Vec<_>>().join(" ").to_lowercase();
    let duration = candidate.get("duration").and_then(Value::as_f64).unwrap_or(1.0).max(1.0);
    let scene_changes = candidate.get("scene_changes").and_then(Value::as_u64).unwrap_or(0) as f64;
    let words: Vec<&str> = lower
        .split(|character: char| {
            !(character.is_alphanumeric() || character == '_' || character == '\'')
        })
        .filter(|word| !word.is_empty())
        .collect();
    let count = words.len();

    if count < 12 {
        return json!({"id": id, "score": 0.0, "reason": "Too little dialogue"});
    }

    let rate = count as f64 / duration * 60.0;
    let mut score = 35.0_f64;
    let mut reasons: Vec<&str> = Vec::new();
    let hook_hits = HOOK_TERMS.iter().filter(|term| lower.contains(**term)).count();
    let payoff_hits = PAYOFF_TERMS.iter().filter(|term| lower.contains(**term)).count();
    let questions = lower.matches('?').count();
    let exclamations = lower.matches('!').count();
    let second_person = words.iter().filter(|word| {
        matches!(**word, "you" | "your" | "you're" | "youre")
    }).count();
    let unique_words = words.iter().copied().collect::<std::collections::HashSet<_>>().len();
    let repeated_ratio = unique_words as f64 / count.max(1) as f64;

    if hook_hits > 0 {
        score += (7.0 + 3.0 * hook_hits.saturating_sub(1) as f64).min(20.0);
        reasons.push("strong hook language");
    }
    if payoff_hits > 0 {
        score += (5.0 + 2.0 * payoff_hits.saturating_sub(1) as f64).min(12.0);
        reasons.push("story/payoff language");
    }
    if questions > 0 {
        score += (questions as f64 * 3.0).min(8.0);
        reasons.push("curiosity/questions");
    }
    if exclamations > 0 {
        score += (exclamations as f64 * 1.5).min(5.0);
        reasons.push("high-energy phrasing");
    }
    if second_person >= 3 {
        score += 4.0;
        reasons.push("direct audience address");
    }
    if (85.0..=190.0).contains(&rate) {
        score += 12.0;
        reasons.push("lively speech pace");
    } else if (60.0..85.0).contains(&rate) || (190.0..=220.0).contains(&rate) {
        score += 6.0;
    } else if rate < 45.0 {
        score -= 8.0;
    }
    if count >= 55 { score += 5.0; }
    if count > 150 { score -= 5.0; }
    if repeated_ratio > 0.88 { score -= 5.0; }
    if ["and ", "but ", "so ", "because ", "then ", "uh ", "um "]
        .iter().any(|prefix| lower.starts_with(prefix))
    {
        score -= 5.0;
    }
    if scene_changes > 0.0 {
        score += (scene_changes * 1.2).min(6.0);
        reasons.push("visual scene changes");
    }

    let score = score.clamp(0.0, 100.0);
    let reason = if reasons.is_empty() {
        "dialogue density and pacing".to_string()
    } else {
        reasons.join(", ")
    };
    json!({"id": id, "score": score, "reason": reason})
}

#[derive(Clone, Debug)]
struct TranscriptWindowSegment {
    start: f64,
    end: f64,
    text: String,
}

fn build_candidate_windows(input: &Value) -> Result<Value, String> {
    let duration = input.get("duration").and_then(Value::as_f64)
        .filter(|value| value.is_finite() && *value > 0.0)
        .ok_or_else(|| "build-candidate-windows requires a positive finite duration".to_string())?;
    let clip_seconds = input.get("clip_seconds").and_then(Value::as_u64)
        .filter(|value| *value > 0)
        .ok_or_else(|| "build-candidate-windows requires a positive clip_seconds integer".to_string())?;
    let clip_length = clip_seconds as f64;
    if duration <= clip_length {
        return Ok(Value::Array(Vec::new()));
    }

    let hop = ((clip_seconds / 3).max(10).min(18)) as usize;
    let max_start = (duration - clip_length).trunc() as usize;
    let mut starts = (0..=max_start).step_by(hop).collect::<Vec<_>>();
    if starts.last().copied() != Some(max_start) {
        starts.push(max_start);
    }

    let mut segments = input.get("segments").and_then(Value::as_array)
        .into_iter().flatten().filter_map(|row| {
            let start = row.get("start").and_then(Value::as_f64)?;
            let end = row.get("end").and_then(Value::as_f64)?;
            let text = row.get("text").and_then(Value::as_str)?.trim().to_string();
            if !start.is_finite() || !end.is_finite() || end <= start || text.is_empty() {
                return None;
            }
            Some(TranscriptWindowSegment { start, end, text })
        }).collect::<Vec<_>>();
    segments.sort_by(|left, right| left.start.total_cmp(&right.start));

    let mut scene_times = input.get("scene_times").and_then(Value::as_array)
        .into_iter().flatten().filter_map(Value::as_f64)
        .filter(|value| value.is_finite()).collect::<Vec<_>>();
    scene_times.sort_by(f64::total_cmp);

    let empty_audio_profile = Value::Null;
    let audio_profile = input.get("audio_profile").unwrap_or(&empty_audio_profile);
    let rms = audio_profile.get("rms").and_then(Value::as_array)
        .map(|values| values.iter().filter_map(Value::as_f64)
            .filter(|value| value.is_finite()).collect::<Vec<_>>())
        .unwrap_or_default();
    let p90 = audio_profile.get("p90").and_then(Value::as_f64)
        .filter(|value| value.is_finite()).unwrap_or(0.0);
    let mut sorted_rms = rms.clone();
    sorted_rms.sort_by(f64::total_cmp);
    let median = sorted_rms.get(sorted_rms.len() / 2).copied().unwrap_or(0.0).max(1.0);

    let mut segment_cursor = 0usize;
    let mut scene_cursor = 0usize;
    let mut windows = Vec::with_capacity(starts.len());

    for (index, start_value) in starts.into_iter().enumerate() {
        let start = start_value as f64;
        let end = duration.min(start + clip_length);

        while segment_cursor < segments.len() && segments[segment_cursor].end <= start {
            segment_cursor += 1;
        }
        let mut segment_index = segment_cursor;
        let mut transcript_parts = Vec::new();
        while segment_index < segments.len() && segments[segment_index].start < end {
            let segment = &segments[segment_index];
            if segment.end > start {
                transcript_parts.push(segment.text.as_str());
            }
            segment_index += 1;
        }
        let transcript = transcript_parts.join(" ").trim().to_string();

        while scene_cursor < scene_times.len() && scene_times[scene_cursor] <= start {
            scene_cursor += 1;
        }
        let mut scene_index = scene_cursor;
        let mut scene_changes = 0usize;
        while scene_index < scene_times.len() && scene_times[scene_index] < end {
            scene_changes += 1;
            scene_index += 1;
        }

        let audio_score = if rms.is_empty() {
            0.0
        } else {
            let left = (start.trunc() as usize).min(rms.len());
            let right = (end.trunc() as usize + 1).max(left + 1).min(rms.len());
            let block = if left < right { &rms[left..right] } else { &[] };
            if block.is_empty() {
                0.0
            } else {
                let sum: f64 = block.iter().sum();
                let average = sum / block.len() as f64;
                let peak = block.iter().copied().fold(0.0_f64, f64::max);
                let peak_ratio = peak / median;
                let average_ratio = average / median;
                let mut score = (peak_ratio.max(1.0).log2() * 3.0).clamp(0.0, 12.0);
                score += ((average_ratio - 1.0) * 2.0).clamp(0.0, 5.0);
                if p90 > 0.0 && peak >= p90 {
                    score += 2.0;
                }
                (score.min(18.0) * 10.0).round() / 10.0
            }
        };

        windows.push(json!({
            "id": index + 1,
            "start": start,
            "end": end,
            "transcript": transcript,
            "scene_changes": scene_changes,
            "audio_score": audio_score,
        }));
    }

    Ok(Value::Array(windows))
}

fn score_candidates(input: &Value) -> Result<Value, String> {
    let candidates = input.as_array()
        .ok_or_else(|| "score-candidates expects a JSON array on standard input".to_string())?;
    let results = candidates.iter().map(score_transcript_candidate).collect::<Vec<_>>();
    Ok(Value::Array(results))
}

fn read_json_stdin() -> Result<Value, String> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input)
        .map_err(|error| format!("could not read score-candidates input: {error}"))?;
    serde_json::from_str(&input)
        .map_err(|error| format!("invalid score-candidates JSON: {error}"))
}


fn run_ffmpeg(input: &Value) -> Result<Value, String> {
    let args = input.get("args").and_then(Value::as_array)
        .ok_or_else(|| "run-ffmpeg expects an args array".to_string())?;
    let mut command = Command::new("ffmpeg");
    for argument in args {
        let value = argument.as_str()
            .ok_or_else(|| "run-ffmpeg arguments must all be strings".to_string())?;
        command.arg(value);
    }
    if let Some(directory) = input.get("cwd").and_then(Value::as_str) {
        let path = Path::new(directory);
        if !path.is_dir() {
            return Err(format!("FFmpeg working directory does not exist: {}", path.display()));
        }
        command.current_dir(path);
    }
    let output = command.output()
        .map_err(|error| format!("could not launch bundled FFmpeg: {error}"))?;
    Ok(json!({
        "returncode": output.status.code().unwrap_or(1),
        "stdout": String::from_utf8_lossy(&output.stdout),
        "stderr": String::from_utf8_lossy(&output.stderr),
    }))
}

fn run() -> Result<(), String> {
    let mut arguments = env::args_os().skip(1);
    let command = arguments.next().ok_or_else(||
        "usage: soe-core --version | scan-files <directory> <extension...> | probe-media <file> | build-candidate-windows (JSON on stdin) | score-candidates (JSON on stdin) | run-ffmpeg (JSON on stdin)".to_string())?;

    if command == OsStr::new("--version") {
        println!("{{\"engine\":\"SOE Core\",\"version\":\"0.3.0\"}}");
        return Ok(());
    }
    if command == OsStr::new("probe-media") {
        let path = arguments.next().map(PathBuf::from)
            .ok_or_else(|| "probe-media requires a file path".to_string())?;
        let json = probe_media(&path)?;
        print!("{json}");
        return Ok(());
    }
    if command == OsStr::new("build-candidate-windows") {
        let input = read_json_stdin()?;
        let result = build_candidate_windows(&input)?;
        println!("{result}");
        return Ok(());
    }
    if command == OsStr::new("score-candidates") {
        let input = read_json_stdin()?;
        let result = score_candidates(&input)?;
        println!("{result}");
        return Ok(());
    }
    if command == OsStr::new("run-ffmpeg") {
        let input = read_json_stdin()?;
        let result = run_ffmpeg(&input)?;
        println!("{result}");
        return Ok(());
    }
    if command != OsStr::new("scan-files") {
        return Err("unknown command; expected scan-files, probe-media, build-candidate-windows, score-candidates, run-ffmpeg, or --version".to_string());
    }

    let directory = arguments.next().map(PathBuf::from)
        .ok_or_else(|| "scan-files requires a directory".to_string())?;
    let extensions = arguments.map(|value|
        value.to_string_lossy().trim_start_matches('.').to_ascii_lowercase())
        .filter(|value| !value.is_empty()).collect::<Vec<_>>();
    if extensions.is_empty() {
        return Err("scan-files requires at least one file extension".to_string());
    }

    let files = scan_media_files(&directory, &extensions)?;
    print_files(&files);
    Ok(())
}

fn main() {
    if let Err(error) = run() {
        eprintln!("{error}");
        std::process::exit(2);
    }
}

#[cfg(test)]
mod tests {
    use super::{build_candidate_windows, probe_media, run_ffmpeg, scan_media_files, score_candidates};
    use std::fs;
    use std::path::PathBuf;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn temporary_directory() -> PathBuf {
        let nonce = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
        let path = std::env::temp_dir().join(format!("soe-core-test-{}-{nonce}", std::process::id()));
        fs::create_dir_all(&path).unwrap();
        path
    }



    #[test]
    fn build_candidate_windows_preserves_transcript_scene_and_audio_evidence() {
        let input = serde_json::json!({
            "duration": 80.0,
            "clip_seconds": 45,
            "segments": [
                {"start": 0.0, "end": 20.0, "text": "Opening"},
                {"start": 18.0, "end": 50.0, "text": "The payoff"},
                {"start": 50.0, "end": 80.0, "text": "Final moment"}
            ],
            "scene_times": [10.0, 20.0, 40.0, 55.0],
            "audio_profile": {"rms": vec![10.0; 80], "p90": 10.0}
        });
        let rows = build_candidate_windows(&input).unwrap();
        assert_eq!(rows.as_array().unwrap().len(), 4);
        assert_eq!(rows[0]["start"], 0.0);
        assert_eq!(rows[0]["end"], 45.0);
        assert_eq!(rows[0]["transcript"], "Opening The payoff");
        assert_eq!(rows[0]["scene_changes"], 3);
        assert_eq!(rows[0]["audio_score"], 2.0);
        assert_eq!(rows[3]["start"], 35.0);
        assert_eq!(rows[3]["end"], 80.0);
        assert_eq!(rows[3]["transcript"], "The payoff Final moment");
    }

    #[test]
    fn build_candidate_windows_avoids_duplicate_final_window() {
        let input = serde_json::json!({
            "duration": 105.5,
            "clip_seconds": 45,
            "segments": [],
            "scene_times": [],
            "audio_profile": {"rms": [], "p90": 0.0}
        });
        let rows = build_candidate_windows(&input).unwrap();
        let starts = rows.as_array().unwrap().iter()
            .filter_map(|row| row["start"].as_f64()).collect::<Vec<_>>();
        assert_eq!(starts, vec![0.0, 15.0, 30.0, 45.0, 60.0]);
    }

    #[test]
    fn build_candidate_windows_rejects_invalid_input() {
        let input = serde_json::json!({"duration": 60.0, "clip_seconds": 0});
        assert!(build_candidate_windows(&input).is_err());
    }

    #[test]
    fn run_ffmpeg_rejects_non_string_arguments() {
        let input = serde_json::json!({"args": ["-version", 5]});
        assert!(run_ffmpeg(&input).unwrap_err().contains("arguments must all be strings"));
    }

    #[test]
    fn score_candidates_ranks_twelve_word_story_transcript() {
        let input = serde_json::json!([{
            "id": 7,
            "duration": 10.0,
            "scene_changes": 2,
            "transcript": "Bro wait what happened? We found the secret and then everything changed!"
        }]);
        let results = score_candidates(&input).unwrap();
        assert_eq!(results[0]["id"], 7);
        assert!(results[0]["score"].as_f64().unwrap() > 35.0);
        assert!(results[0]["reason"].as_str().unwrap().contains("strong hook language"));
    }

    #[test]
    fn score_candidates_marks_short_transcripts_as_insufficient() {
        let input = serde_json::json!([{
            "id": 2,
            "duration": 30.0,
            "scene_changes": 0,
            "transcript": "No way bro"
        }]);
        let results = score_candidates(&input).unwrap();
        assert_eq!(results[0]["score"], 0.0);
        assert_eq!(results[0]["reason"], "Too little dialogue");
    }

    #[test]
    fn score_candidates_rejects_non_array_input() {
        let input = serde_json::json!({"id": 1});
        assert!(score_candidates(&input).is_err());
    }

    #[test]
    fn probe_media_rejects_missing_files() {
        let root = temporary_directory();
        let result = probe_media(&root.join("missing.mp4"));
        assert!(result.unwrap_err().contains("does not exist"));
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn scans_only_allowed_top_level_files_case_insensitively() {
        let root = temporary_directory();
        fs::write(root.join("capture.MP4"), b"video").unwrap();
        fs::write(root.join("audio.wav"), b"audio").unwrap();
        fs::write(root.join("notes.txt"), b"text").unwrap();
        fs::create_dir(root.join("nested")).unwrap();
        fs::write(root.join("nested").join("inside.mp4"), b"nested").unwrap();

        let files = scan_media_files(&root, &["mp4".to_string(), "mkv".to_string()]).unwrap();
        assert_eq!(files.len(), 1);
        assert_eq!(files[0].path.file_name().unwrap(), "capture.MP4");
        assert_eq!(files[0].size_bytes, 5);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn rejects_missing_directories() {
        let root = temporary_directory();
        let result = scan_media_files(&root.join("missing"), &["mp4".to_string()]);
        assert!(result.is_err());
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn results_are_sorted_by_modified_time_then_path() {
        let root = temporary_directory();
        fs::write(root.join("b.mp4"), b"b").unwrap();
        fs::write(root.join("a.mp4"), b"a").unwrap();
        let files = scan_media_files(&root, &["mp4".to_string()]).unwrap();
        assert!(files.windows(2).all(|pair| {
            (pair[0].modified_ns, &pair[0].path) <= (pair[1].modified_ns, &pair[1].path)
        }));
        fs::remove_dir_all(root).unwrap();
    }
}
