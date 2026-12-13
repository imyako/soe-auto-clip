# SOE desktop preview packages

Use this lane to try a specific source revision without changing the latest
stable release. A maintainer pushes that revision (with the preview workflow
present) to a trusted branch named `preview/soe-*`; for example,
`preview/soe-test`. The branch push starts **SOE desktop preview packages**.
Do not merge simply to create a test installer.

Open the matching Actions run and confirm that its commit is the requested
revision. Both platform jobs must pass before treating the preview as complete.
Download the artifact you need from **Artifacts** while signed in to GitHub.
Artifacts expire after 14 days and contain a package, its SHA-256 file, and
a text file recording the source commit, run ID, and attempt.

- **Windows x64:** extract the artifact archive, compare the checksum with
  `Get-FileHash .\SOE-Preview-Setup.exe -Algorithm SHA256`, and run the installer.
  Use the distinct SOE preview defaults. The preview shortcut runs the app
  directly; it does not run the stable updater.
- **Apple Silicon macOS:** extract the artifact archive, use
  `shasum -a 256 -c SOE-Preview-macOS-arm64.zip.sha256`, and extract the inner
  ZIP. Open **SOE Preview.app** without replacing the existing stable app.

Close stable SOE before launching a preview; they use the same local server
port. Preview settings and exports are isolated (under the platform's
`YaKo/SOE Preview` data directory). Do not enable production publishing
credentials or queues when testing. A successful package job proves the
bundled dashboard and tooling started on the runner, not that creator
attribution is correct on real streams.

The workflow has read-only repository permissions, creates no GitHub Release,
and never invokes the stable release updater or cleanup.
