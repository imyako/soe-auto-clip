use std::env;
use std::ffi::OsStr;
use std::fs;
use std::path::{Path, PathBuf};
use std::time::UNIX_EPOCH;
use std::process::Command;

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

fn run() -> Result<(), String> {
    let mut arguments = env::args_os().skip(1);
    let command = arguments.next().ok_or_else(||
        "usage: soe-core --version | scan-files <directory> <extension...> | probe-media <file>".to_string())?;

    if command == OsStr::new("--version") {
        println!("{{\"engine\":\"SOE Core\",\"version\":\"0.2.0\"}}");
        return Ok(());
    }
    if command == OsStr::new("probe-media") {
        let path = arguments.next().map(PathBuf::from)
            .ok_or_else(|| "probe-media requires a file path".to_string())?;
        let json = probe_media(&path)?;
        print!("{json}");
        return Ok(());
    }
    if command != OsStr::new("scan-files") {
        return Err("unknown command; expected scan-files, probe-media, or --version".to_string());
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
    use super::{probe_media, scan_media_files};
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
