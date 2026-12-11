# Contributing to SOE

Thanks for helping build SOE. Keep changes focused, testable, and easy to review.

## Branch and pull-request workflow

1. Start from the latest `main`.
2. Create a short-lived branch named `feat/<topic>`, `fix/<topic>`, or `docs/<topic>`.
3. Group one coherent feature or fix into one pull request. Avoid committing every tiny edit directly to `main`.
4. If another developer is working at the same time, use a separate branch and do not force-push or overwrite their branch. Sync from `main` before starting new work.
5. Use a descriptive Conventional Commit title, such as `fix(editor): prevent duplicate captions`.
6. Run the Python tests and dashboard checks before requesting review.
7. Open a pull request with the included template. Explain the user-visible behavior, test results, and any platform-specific limitations.
8. Merge through **Squash and merge** after checks pass and review is complete. Delete the short-lived feature branch after merge.

## Commit and release rules

- Do not push routine feature work directly to `main`.
- Do not rewrite or force-push the shared `main` history.
- Keep one PR focused on one user-visible outcome.
- Release builds must not delete older releases or tags. Older installers are rollback artifacts.
- Do not publish a release until the relevant CI and packaging jobs pass.

## Quality bar

- Add regression tests for bugs.
- Keep user media, credentials, tokens, and generated clips out of Git.
- Prefer official platform APIs and user-authorized access.
- Document Windows and macOS differences when they affect behavior.
