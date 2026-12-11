# Contributing to SOE Auto-Clip

Thanks for helping improve SOE. The goal is a dependable, local-first creator tool—not a demo that only works on one machine.

## Before opening an issue

Search existing issues first. For bugs, include the SOE version or commit, Windows version, Python version, the exact steps to reproduce, and the relevant error message. Remove personal information and secrets from logs.

For feature ideas, explain the creator problem first, then describe the smallest useful behavior that would solve it.

## Local development

SOE is currently Windows-first and uses Python 3.11 or newer. Install FFmpeg and make sure both `ffmpeg` and `ffprobe` are available on PATH.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
py -3 -m pip install -r requirements.txt
$env:PYTHONPATH = (Join-Path $PWD "src")
py -3 -m unittest discover -s tests -v
```

The dashboard is a local HTML page. GitHub Actions validates its inline JavaScript with Node.js and checks the Windows package and PowerShell installer on a Windows runner.

## Engineering expectations

- Keep creator media, OAuth credentials, tokens, local settings, and generated clips out of Git.
- Prefer small, testable modules and explicit error messages.
- Add or update automated tests when behavior changes.
- Validate inputs at API boundaries; never silently treat missing analytics as zero.
- Keep automatic publishing opt-in to the creator's own authorized account and honor the selected privacy setting.
- Do not bypass private, age-gated, DRM-protected, or sign-in-only media restrictions.
- Use only music and source material that the user owns or is authorized to process and publish.
- Update the README or relevant documentation when setup, behavior, or limitations change.

## Pull requests

Open a focused pull request with a clear summary, motivation, test evidence, and any known limitations. Complete the pull-request checklist. Do not claim a Windows end-to-end test unless it was run on a real Windows machine.
