# Development Guide

## Supported user installation

Windows users should install SOE from the [latest GitHub Release](https://github.com/imyako/soe-auto-clip/releases/latest). The single `SOE-Setup.exe` installs the application and bundled media tools. Python and FFmpeg are not required for normal use.

## Source development

Requirements: Windows 10/11, Python 3.11+, stable Rust toolchain (rustup/cargo), Git, and internet access. FFmpeg and FFprobe are bundled in the Windows installer; source developers may install them separately and make sure they are on `PATH`.

Install dependencies and run the application:

```powershell
py -3 -m pip install -r requirements.txt
cargo build --release --manifest-path rust/soe-core/Cargo.toml
$env:PYTHONPATH = (Join-Path $PWD "src")
py -3 src/soe_app.py
```

Run the automated test suite:

```powershell
$env:PYTHONPATH = (Join-Path $PWD "src")
py -3 -m unittest discover -s tests -v
cargo test --manifest-path rust/soe-core/Cargo.toml
```

The Python bridge prefers `rust/soe-core/target/release/soe-core.exe` (Windows) or `soe-core` (Unix). Set `SOE_CORE_EXE` to override the executable path. If the binary is absent or fails, SOE transparently uses the Python scanner.

## Windows release packaging

The GitHub Actions release workflow builds:

- `SOE.exe`: the one-file desktop application.
- `SOE-Updater.exe`: checks for and installs the latest checksum-verified release.
- `SOE-Setup.exe`: the one-file Windows installer, including the Rust core, FFmpeg, FFprobe and yt-dlp.

The workflow compiles the Rust core with Cargo, embeds it inside the one-file SOE.exe with PyInstaller, and uses Inno Setup on a Windows runner. A successful CI run builds a release and removes superseded automated `soe-build-*` and `soe-manual-*` releases while preserving semantic-version releases.

## Runtime data and credentials

SOE keeps editable settings, credentials, queues, downloads, and finished clips under `%LOCALAPPDATA%\\YaKo\\SOE`. Never commit `review_data/`, OAuth client JSON, OAuth tokens, private media, generated clips, or local music files.

## Debugging

Packaged application logs are written to:

```text
%LOCALAPPDATA%\\YaKo\\SOE\\logs\\soe.log
```

If an app fails to start, check that log before changing credentials or reinstalling.
