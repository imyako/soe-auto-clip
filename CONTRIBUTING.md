# Contributing to SOE

Thanks for helping build SOE. Keep changes focused, testable, and easy to review.

## Where changes belong

| Path | Keep here |
| --- | --- |
| [`src/`](src/) | Desktop launcher, discovery, editing, review, and publishing code. |
| [`assets/`](assets/) | Dashboard UI and static artwork. [`soe-mark.svg`](assets/soe-mark.svg) is the logo source used to generate app icons. |
| [`rust/soe-core/`](rust/soe-core/) | Rust media helper and its Cargo manifest. |
| [`scripts/`](scripts/) and [`installer/`](installer/) | Icon generation, package smoke checks, and the Windows installer recipe. |
| [`docs/`](docs/) and [`skills/`](skills/) | User and development guides, architecture and branding notes, and editorial playbooks. |
| [`tests/`](tests/) | Regression tests close to the behavior they verify. |
| [`.github/`](.github/) | CI, release workflow definitions, and issue and PR templates. |

Keep the root for entry-point documents and project configuration. Commit the
editable source or build recipe, not generated icons, installers, logs, or
local media. Put finished downloadable installers in GitHub Releases. Verify
packaging references and both platform builds before moving a bundled file.

## Branch and pull-request workflow

1. Start from the latest `main`.
2. Create a short-lived branch named `feat/<topic>`, `fix/<topic>`, or `docs/<topic>`.
3. Every bug fix, even a small one, must use a `fix/<topic>` branch and its own pull request or a clearly scoped bug-fix PR. Never hotfix `main` directly. Group related fixes into one reviewable change set instead of creating scattered commits.
4. If another developer is working at the same time, use a separate branch and do not force-push or overwrite their branch. Sync from `main` before starting new work.
5. Use a descriptive Conventional Commit title, such as `fix(editor): prevent duplicate captions`.
6. Run the Python tests and dashboard checks before requesting review.
7. Open a pull request with the included template. Explain the user-visible behavior, test results, and any platform-specific limitations.
8. Merge through **Squash and merge** after checks pass and review is complete. Delete the short-lived feature branch after merge.

## Commit and release rules

- Do not push feature work or bug fixes directly to `main`; every bug fix goes through a PR.
- Do not rewrite or force-push the shared `main` history.
- Keep one PR focused on one user-visible outcome.
- Preserve stable releases and source tags as rollback targets. After a replacement Preview passes startup checks and both installer downloads are verified, retire only the superseded public Preview release entries. Do not delete their tags, alter Latest, or change an installed app or its data.
- Do not publish a release until the relevant CI and packaging jobs pass.

## Quality bar

- Add regression tests for bugs.
- Keep user media, credentials, tokens, and generated clips out of Git.
- Prefer official platform APIs and user-authorized access.
- Document Windows and macOS differences when they affect behavior.
