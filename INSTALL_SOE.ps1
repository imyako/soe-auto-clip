param(
    [string]$InstallDir = $(if ($env:SOE_INSTALL_DIR) { $env:SOE_INSTALL_DIR } else { Join-Path $env:LOCALAPPDATA "Programs\SOE" })
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$pythonLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
if (-not $pythonLauncher) {
    throw "Python 3.11 or newer is required. Install Python from https://www.python.org/downloads/windows/ and rerun INSTALL_SOE.bat."
}
& $pythonLauncher.Source -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "SOE requires Python 3.11 or newer. Update Python and rerun INSTALL_SOE.bat."
}
$repoName = "imyako/soe-auto-clip"
$apiUrl = "https://api.github.com/repos/$repoName/releases/latest"
$headers = @{
    "User-Agent" = "SOE-Windows-Installer"
    "Accept" = "application/vnd.github+json"
}
$tempDir = Join-Path $env:TEMP ("SOE-Install-" + [guid]::NewGuid().ToString("N"))

try {
    Write-Host "Checking the latest verified SOE release..." -ForegroundColor Cyan
    $release = Invoke-RestMethod -Uri $apiUrl -Headers $headers
    $zipAsset = $release.assets | Where-Object { $_.name -eq "SOE-windows.zip" } | Select-Object -First 1
    $hashAsset = $release.assets | Where-Object { $_.name -eq "SOE-windows.zip.sha256" } | Select-Object -First 1
    if (-not $zipAsset -or -not $hashAsset) {
        throw "The latest SOE release is missing its Windows ZIP or SHA-256 file."
    }

    New-Item -ItemType Directory -Force -Path $tempDir | Out-Null
    $zipPath = Join-Path $tempDir "SOE-windows.zip"
    $hashPath = Join-Path $tempDir "SOE-windows.zip.sha256"
    Invoke-WebRequest -Uri $zipAsset.browser_download_url -OutFile $zipPath -Headers @{ "User-Agent" = "SOE-Windows-Installer" }
    Invoke-WebRequest -Uri $hashAsset.browser_download_url -OutFile $hashPath -Headers @{ "User-Agent" = "SOE-Windows-Installer" }

    $expectedHash = ((Get-Content -Raw $hashPath) -split "\s+")[0].ToLowerInvariant()
    if ($expectedHash -notmatch "^[0-9a-f]{64}$") {
        throw "The release SHA-256 file is malformed."
    }
    $actualHash = (Get-FileHash -Path $zipPath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actualHash -ne $expectedHash) {
        throw "SOE package verification failed. The downloaded ZIP does not match its SHA-256 checksum."
    }

    $extractDir = Join-Path $tempDir "app"
    New-Item -ItemType Directory -Force -Path $extractDir | Out-Null
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [System.IO.Compression.ZipFile]::OpenRead($zipPath)
    try {
        $root = [System.IO.Path]::GetFullPath($extractDir).TrimEnd([System.IO.Path]::DirectorySeparatorChar) + [System.IO.Path]::DirectorySeparatorChar
        foreach ($entry in $archive.Entries) {
            $target = [System.IO.Path]::GetFullPath((Join-Path $extractDir $entry.FullName))
            if (-not $target.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)) {
                throw "The release archive contains an unsafe path: $($entry.FullName)"
            }
        }
    }
    finally {
        $archive.Dispose()
    }
    [System.IO.Compression.ZipFile]::ExtractToDirectory($zipPath, $extractDir)

    $required = @("START_SOE.bat", "soe_updater.py", "soe_setup.py", "soe_twitch_auto_ingest.py", "soe_clip_factory.py", "soe_youtube_uploader.py", "soe_music_trends.py", "soe_learning.py", "twitch_auto.html")
    foreach ($name in $required) {
        if (-not (Test-Path (Join-Path $extractDir $name) -PathType Leaf)) {
            throw "The Windows package is missing required file: $name"
        }
    }

    New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
    # Copy root runtime files only. Existing settings, OAuth credentials, music,
    # downloaded sources, edits, queues, and the Python environment are preserved.
    Get-ChildItem -Path $extractDir -File | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination $InstallDir -Force
    }
    Set-Content -NoNewline -Path (Join-Path $InstallDir ".soe_installed_release") -Value $release.tag_name

    $launcher = Join-Path $InstallDir "START_SOE.bat"
    $startMenu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
    New-Item -ItemType Directory -Force -Path $startMenu | Out-Null
    $shortcutPath = Join-Path $startMenu "SOE Auto-Clip.lnk"
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($shortcutPath)
    $shortcut.TargetPath = Join-Path $env:WINDIR "System32\cmd.exe"
    $shortcut.Arguments = '/c ""' + $launcher + '""'
    $shortcut.WorkingDirectory = $InstallDir
    $shortcut.Description = "Start SOE Auto-Clip"
    $shortcut.Save()

    Write-Host ""
    Write-Host "SOE installed successfully." -ForegroundColor Green
    Write-Host "Location: $InstallDir"
    Write-Host "Version: $($release.tag_name)"
    Write-Host "A Start Menu shortcut named 'SOE Auto-Clip' was created."
    Write-Host "Your existing local settings and media folders were not deleted."
    Write-Host "Starting SOE..."
    Start-Process -FilePath (Join-Path $env:WINDIR "System32\cmd.exe") -ArgumentList @("/c", "`"$launcher`"") -WorkingDirectory $InstallDir
}
catch {
    Write-Host ""
    Write-Host "SOE installation failed: $($_.Exception.Message)" -ForegroundColor Red
    throw
}
finally {
    if (Test-Path $tempDir) {
        Remove-Item -Path $tempDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
