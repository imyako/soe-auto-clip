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
            "format=duration,format_name:stream=codec_type,codec_name,width,height,sample_rate,channels,profile,pix_fmt,sample_aspect_ratio,field_order,r_frame_rate,avg_frame_rate,bit_rate",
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

fn score_candidates(input: &Value) -> Result<Value, String> {
    let candidates = input.as_array()
        .ok_or_else(|| "score-candidates expects a JSON array on standard input".to_string())?;
    let results = candidates.iter().map(score_transcript_candidate).collect::<Vec<_>>();
    Ok(Value::Array(results))
}


fn audio_window_score(
    rms: &[f64],
    p90: f64,
    median: f64,
    start: f64,
    end: f64,
) -> f64 {
    if rms.is_empty() {
        return 0.0;
    }
    let left = (start.max(0.0) as usize).min(rms.len());
    if left >= rms.len() {
        return 0.0;
    }
    let right = ((end.max(0.0) as usize).saturating_add(1))
        .min(rms.len())
        .max((left + 1).min(rms.len()));
    let block = &rms[left..right];
    if block.is_empty() {
        return 0.0;
    }

    let average = block.iter().sum::<f64>() / block.len() as f64;
    let peak = block.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    let baseline = median.max(1.0);
    let peak_ratio = peak / baseline;
    let average_ratio = average / baseline;
    let mut score = (peak_ratio.max(1.0).log2() * 3.0).clamp(0.0, 12.0);
    score += ((average_ratio - 1.0) * 2.0).clamp(0.0, 5.0);
    if p90 > 0.0 && peak >= p90 {
        score += 2.0;
    }
    (score.min(18.0) * 10.0).round() / 10.0
}

fn build_candidate_windows(input: &Value) -> Result<Value, String> {
    let duration = input.get("duration").and_then(Value::as_f64)
        .ok_or_else(|| "build-candidate-windows requires a numeric duration".to_string())?;
    let clip_seconds = input.get("clip_seconds").and_then(Value::as_u64)
        .ok_or_else(|| "build-candidate-windows requires a positive integer clip_seconds".to_string())?;
    if !duration.is_finite() || duration <= clip_seconds as f64 {
        return Err("duration must be longer than clip_seconds".to_string());
    }
    if clip_seconds == 0 {
        return Err("clip_seconds must be greater than zero".to_string());
    }

    let raw_segments = input.get("segments").and_then(Value::as_array)
        .ok_or_else(|| "build-candidate-windows requires a segments array".to_string())?;
    let mut segments: Vec<(f64, f64, String)> = Vec::with_capacity(raw_segments.len());
    for row in raw_segments {
        let start = row.get("start").and_then(Value::as_f64)
            .ok_or_else(|| "each segment requires a numeric start".to_string())?;
        let end = row.get("end").and_then(Value::as_f64)
            .ok_or_else(|| "each segment requires a numeric end".to_string())?;
        let text = row.get("text").and_then(Value::as_str)
            .ok_or_else(|| "each segment requires text".to_string())?;
        if !start.is_finite() || !end.is_finite() || end < start {
            return Err("segment timestamps must be finite and ordered".to_string());
        }
        if segments.last().is_some_and(|previous| start < previous.0) {
            return Err("segments must be ordered by start time".to_string());
        }
        segments.push((start, end, text.to_string()));
    }

    let raw_scene_times = input.get("scene_times").and_then(Value::as_array)
        .ok_or_else(|| "build-candidate-windows requires a scene_times array".to_string())?;
    let mut scene_times: Vec<f64> = raw_scene_times.iter().map(|value| {
        value.as_f64().ok_or_else(|| "scene timestamps must be numeric".to_string())
    }).collect::<Result<_, _>>()?;
    if scene_times.iter().any(|value| !value.is_finite()) {
        return Err("scene timestamps must be finite".to_string());
    }
    scene_times.sort_by(f64::total_cmp);

    let audio_profile = input.get("audio_profile");
    let rms: Vec<f64> = audio_profile
        .and_then(|profile| profile.get("rms"))
        .and_then(Value::as_array)
        .map(|values| values.iter().filter_map(Value::as_f64).collect())
        .unwrap_or_default();
    if rms.iter().any(|value| !value.is_finite() || *value < 0.0) {
        return Err("audio RMS values must be finite and non-negative".to_string());
    }
    let p90 = audio_profile
        .and_then(|profile| profile.get("p90"))
        .and_then(Value::as_f64)
        .unwrap_or(0.0)
        .max(0.0);

    // The audio baseline is constant for a recording. Sort a copy once, rather
    // than sorting the complete RMS profile again for every candidate window.
    // Keep the original RMS order intact because each window indexes by time.
    let mut sorted_rms = rms.clone();
    sorted_rms.sort_by(f64::total_cmp);
    let median = if sorted_rms.is_empty() { 0.0 } else { sorted_rms[sorted_rms.len() / 2] };

    let hop = (clip_seconds / 3).clamp(10, 18) as usize;
    let last_start = (duration - clip_seconds as f64).trunc().max(0.0) as usize;
    let mut starts: Vec<usize> = (0..=last_start).step_by(hop).collect();
    if starts.last().copied() != Some(last_start) {
        starts.push(last_start);
    }

    let mut windows = Vec::new();
    // Whisper segments are ordered by start time. Advance the first possible
    // overlap once per window instead of rescanning the whole transcript.
    let mut first_segment = 0usize;
    for (window_index, start_value) in starts.into_iter().enumerate() {
        let start = start_value as f64;
        let end = duration.min(start + clip_seconds as f64);
        while first_segment < segments.len() && segments[first_segment].1 <= start {
            first_segment += 1;
        }

        let mut transcript_parts: Vec<&str> = Vec::new();
        for segment in segments.iter().skip(first_segment) {
            if segment.0 >= end {
                break;
            }
            if segment.1 > start && !segment.2.trim().is_empty() {
                transcript_parts.push(segment.2.as_str());
            }
        }
        let transcript = transcript_parts.join(" ").trim().to_string();
        let scene_left = scene_times.partition_point(|value| *value <= start);
        let scene_right = scene_times.partition_point(|value| *value < end);
        let cuts = scene_right.saturating_sub(scene_left);
        let audio_score = audio_window_score(&rms, p90, median, start, end);
        let id = (window_index + 1) as u64;

        let (mut score, mut reason) = if transcript.is_empty() {
            if audio_score >= 7.0 || cuts >= 4 {
                (
                    18.0,
                    if audio_score >= 7.0 {
                        "gameplay audio peaks".to_string()
                    } else {
                        "frequent scene changes".to_string()
                    },
                )
            } else {
                (0.0, "dialogue density and pacing".to_string())
            }
        } else {
            let scored = score_transcript_candidate(&json!({
                "id": id,
                "duration": end - start,
                "scene_changes": cuts,
                "transcript": transcript,
            }));
            (
                scored.get("score").and_then(Value::as_f64).unwrap_or(0.0),
                scored.get("reason").and_then(Value::as_str)
                    .unwrap_or("native transcript scoring unavailable").to_string(),
            )
        };

        score = (score + audio_score).min(100.0);
        if audio_score >= 7.0 {
            reason.push_str(", strong audio events");
        }
        if score <= 0.0 {
            continue;
        }

        windows.push(json!({
            "id": id,
            "start": start,
            "end": end,
            "transcript": transcript,
            "scene_changes": cuts,
            "audio_score": audio_score,
            "score": (score * 10.0).round() / 10.0,
            "reason": reason,
        }));
    }

    Ok(Value::Array(windows))
}

fn read_json_stdin() -> Result<Value, String> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input)
        .map_err(|error| format!("could not read JSON input: {error}"))?;
    serde_json::from_str(&input)
        .map_err(|error| format!("invalid JSON input: {error}"))
}


fn audio_profile_wav(path: &Path) -> Result<Value, String> {
    let bytes = fs::read(path)
        .map_err(|error| format!("cannot read WAV {}: {error}", path.display()))?;
    if bytes.len() < 12 || &bytes[0..4] != b"RIFF" || &bytes[8..12] != b"WAVE" {
        return Err(format!("not a RIFF/WAVE file: {}", path.display()));
    }

    let mut offset = 12usize;
    let mut format: Option<(u16, u16, u32, u16)> = None;
    let mut pcm_data: Option<&[u8]> = None;
    while offset + 8 <= bytes.len() {
        let chunk_id = &bytes[offset..offset + 4];
        let chunk_len = u32::from_le_bytes(bytes[offset + 4..offset + 8].try_into().unwrap()) as usize;
        let chunk_start = offset + 8;
        let chunk_end = chunk_start.checked_add(chunk_len)
            .filter(|end| *end <= bytes.len())
            .ok_or_else(|| format!("truncated WAV chunk in {}", path.display()))?;
        if chunk_id == b"fmt " {
            if chunk_len < 16 {
                return Err("WAV format chunk is shorter than 16 bytes".to_string());
            }
            let format_tag = u16::from_le_bytes(bytes[chunk_start..chunk_start + 2].try_into().unwrap());
            let channels = u16::from_le_bytes(bytes[chunk_start + 2..chunk_start + 4].try_into().unwrap());
            let sample_rate = u32::from_le_bytes(bytes[chunk_start + 4..chunk_start + 8].try_into().unwrap());
            let bits_per_sample = u16::from_le_bytes(bytes[chunk_start + 14..chunk_start + 16].try_into().unwrap());
            format = Some((format_tag, channels, sample_rate, bits_per_sample));
        } else if chunk_id == b"data" {
            pcm_data = Some(&bytes[chunk_start..chunk_end]);
        }
        offset = chunk_end + (chunk_len & 1);
    }

    let (format_tag, channels, sample_rate, bits_per_sample) =
        format.ok_or_else(|| "WAV is missing its format chunk".to_string())?;
    if format_tag != 1 || bits_per_sample != 16 {
        return Err(format!(
            "audio-profile supports PCM 16-bit WAV only (format {format_tag}, {bits_per_sample} bits)"
        ));
    }
    if channels == 0 || sample_rate == 0 {
        return Err("WAV has invalid channel or sample-rate metadata".to_string());
    }
    let data = pcm_data.ok_or_else(|| "WAV is missing its audio data chunk".to_string())?;
    let bytes_per_frame = channels as usize * 2;
    let total_frames = data.len() / bytes_per_frame;
    let frames_per_window = sample_rate as usize;
    if total_frames == 0 || frames_per_window == 0 {
        return Ok(json!({"rms": [], "peak": [], "p90": 0.0}));
    }

    let mut rms_values: Vec<f64> = Vec::new();
    let mut peak_values: Vec<f64> = Vec::new();
    let mut frame_start = 0usize;
    while frame_start < total_frames {
        let frame_end = (frame_start + frames_per_window).min(total_frames);
        let mut square_sum = 0.0_f64;
        let mut peak = 0_i32;
        let mut sample_count = 0usize;
        for frame_index in frame_start..frame_end {
            let mut channel_sum = 0_i64;
            for channel in 0..channels as usize {
                let sample_offset = frame_index * bytes_per_frame + channel * 2;
                let sample = i16::from_le_bytes([
                    data[sample_offset],
                    data[sample_offset + 1],
                ]);
                channel_sum += sample as i64;
            }
            // Match the previous NumPy path: average channels, then quantize to int16.
            let mono_sample = (channel_sum as f64 / channels as f64) as i16;
            let value = mono_sample as f64;
            square_sum += value * value;
            peak = peak.max((mono_sample as i32).abs());
            sample_count += 1;
        }
        if sample_count > 0 {
            rms_values.push((square_sum / sample_count as f64).sqrt());
            peak_values.push(peak as f64);
        }
        frame_start = frame_end;
    }

    let mut sorted = rms_values.clone();
    sorted.sort_by(|left, right| left.total_cmp(right));
    let p90 = if sorted.is_empty() {
        0.0
    } else {
        let position = 0.9 * (sorted.len() - 1) as f64;
        let lower = position.floor() as usize;
        let upper = position.ceil() as usize;
        let fraction = position - lower as f64;
        sorted[lower] * (1.0 - fraction) + sorted[upper] * fraction
    };
    Ok(json!({"rms": rms_values, "peak": peak_values, "p90": p90}))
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
        "usage: soe-core --version | scan-files <directory> <extension...> | probe-media <file> | audio-profile <wav> | score-candidates (JSON on stdin) | build-candidate-windows (JSON on stdin) | run-ffmpeg (JSON on stdin)".to_string())?;

    if command == OsStr::new("--version") {
        println!("{{\"engine\":\"SOE Core\",\"version\":\"0.4.0\"}}");
        return Ok(());
    }
    if command == OsStr::new("probe-media") {
        let path = arguments.next().map(PathBuf::from)
            .ok_or_else(|| "probe-media requires a file path".to_string())?;
        let json = probe_media(&path)?;
        print!("{json}");
        return Ok(());
    }
    if command == OsStr::new("audio-profile") {
        let path = arguments.next().map(PathBuf::from)
            .ok_or_else(|| "audio-profile requires a WAV file path".to_string())?;
        let profile = audio_profile_wav(&path)?;
        println!("{profile}");
        return Ok(());
    }
    if command == OsStr::new("score-candidates") {
        let input = read_json_stdin()?;
        let result = score_candidates(&input)?;
        println!("{result}");
        return Ok(());
    }
    if command == OsStr::new("build-candidate-windows") {
        let input = read_json_stdin()?;
        let result = build_candidate_windows(&input)?;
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
        return Err("unknown command; expected scan-files, probe-media, audio-profile, score-candidates, build-candidate-windows, run-ffmpeg, or --version".to_string());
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
    use super::{audio_profile_wav, build_candidate_windows, probe_media, run_ffmpeg, scan_media_files, score_candidates};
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
    fn audio_profile_reads_pcm16_wav_in_one_second_windows() {
        let root = temporary_directory();
        let path = root.join("audio.wav");
        let samples: [i16; 8] = [1000, 1000, 1000, 1000, 0, -2000, 0, 2000];
        let data = samples.iter().flat_map(|sample| sample.to_le_bytes()).collect::<Vec<_>>();
        let mut wav = Vec::new();
        wav.extend_from_slice(b"RIFF");
        let riff_size = 4 + 8 + 16 + 8 + data.len() as u32;
        wav.extend_from_slice(&riff_size.to_le_bytes());
        wav.extend_from_slice(b"WAVE");
        wav.extend_from_slice(b"fmt ");
        wav.extend_from_slice(&16u32.to_le_bytes());
        wav.extend_from_slice(&1u16.to_le_bytes());
        wav.extend_from_slice(&1u16.to_le_bytes());
        wav.extend_from_slice(&4u32.to_le_bytes());
        wav.extend_from_slice(&8u32.to_le_bytes());
        wav.extend_from_slice(&2u16.to_le_bytes());
        wav.extend_from_slice(&16u16.to_le_bytes());
        wav.extend_from_slice(b"data");
        wav.extend_from_slice(&(data.len() as u32).to_le_bytes());
        wav.extend_from_slice(&data);
        fs::write(&path, wav).unwrap();

        let profile = audio_profile_wav(&path).unwrap();
        assert_eq!(profile["rms"].as_array().unwrap().len(), 2);
        assert!((profile["rms"][0].as_f64().unwrap() - 1000.0).abs() < 0.01);
        assert_eq!(profile["peak"][1], 2000.0);
        assert!(profile["p90"].as_f64().unwrap() > 1300.0);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn audio_profile_rejects_non_wav_data() {
        let root = temporary_directory();
        let path = root.join("invalid.wav");
        fs::write(&path, b"not a wave file").unwrap();
        assert!(audio_profile_wav(&path).unwrap_err().contains("RIFF/WAVE"));
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn build_candidate_windows_preserves_overlap_and_final_window() {
        let input = serde_json::json!({
            "duration": 70.0,
            "clip_seconds": 45,
            "segments": [
                {"start": 0.0, "end": 3.0, "text": "Bro wait what happened?"},
                {"start": 15.0, "end": 19.0, "text": "We found the secret"},
                {"start": 30.0, "end": 42.0, "text": "The driver said wait what happened? Then we found the hidden road and everything changed!"}
            ],
            "scene_times": [10.0, 20.0, 30.0, 60.0],
            "audio_profile": {"rms": [], "p90": 0.0}
        });
        let result = build_candidate_windows(&input).unwrap();
        assert_eq!(result.as_array().unwrap().len(), 3);
        assert_eq!(result[0]["start"], 0.0);
        assert_eq!(result[1]["start"], 15.0);
        assert_eq!(result[2]["start"], 25.0);
        assert_eq!(result[0]["scene_changes"], 3);
        assert!(result[0]["transcript"].as_str().unwrap().contains("Bro wait"));
        assert!(result[1]["transcript"].as_str().unwrap().contains("We found the secret"));
    }

    #[test]
    fn build_candidate_windows_uses_one_recording_wide_audio_baseline() {
        let mut rms = vec![10.0; 70];
        rms[5] = 80.0;
        rms[30] = 80.0;
        rms[60] = 80.0;
        let input = serde_json::json!({
            "duration": 70.0,
            "clip_seconds": 45,
            "segments": [],
            "scene_times": [],
            "audio_profile": {"rms": rms, "p90": 10.0}
        });
        let result = build_candidate_windows(&input).unwrap();
        assert_eq!(result.as_array().unwrap().len(), 3);
        for window in result.as_array().unwrap() {
            assert!(window["audio_score"].as_f64().unwrap() > 7.0);
            assert!(window["reason"].as_str().unwrap().contains("strong audio events"));
        }
    }


    #[test]
    fn build_candidate_windows_keeps_audio_rms_in_time_order() {
        let mut rms = vec![10.0; 70];
        rms[30] = 100.0;
        let input = serde_json::json!({
            "duration": 70.0,
            "clip_seconds": 45,
            "segments": [],
            "scene_times": [],
            "audio_profile": {"rms": rms, "p90": 10.0}
        });
        let result = build_candidate_windows(&input).unwrap();
        assert_eq!(result.as_array().unwrap().len(), 3);
        assert!(result[1]["audio_score"].as_f64().unwrap() > 12.0);
    }

    #[test]
    fn build_candidate_windows_rejects_unsorted_segments_for_safe_fallback() {
        let input = serde_json::json!({
            "duration": 70.0,
            "clip_seconds": 45,
            "segments": [
                {"start": 10.0, "end": 12.0, "text": "later"},
                {"start": 2.0, "end": 3.0, "text": "earlier"}
            ],
            "scene_times": [],
            "audio_profile": {"rms": [], "p90": 0.0}
        });
        assert!(build_candidate_windows(&input).unwrap_err().contains("ordered by start time"));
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
