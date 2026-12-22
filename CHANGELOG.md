# Changelog

## Unreleased

- Restored candidate CI with a required `Candidate checks passed` gate, hash-pinned `pip` bootstrap, and qualified SQLite project sorting (PR #6).
- Decoupled `test-macos` from `Candidate checks passed` while GitHub-hosted macOS arm64 capacity is starved; macOS CI remains visible on every PR/push/dispatch.
- Added a narrow, temporary `pip-audit` exception for `CVE-2026-137940` (`pillow==13.0.0`, fix `13.1.0` not yet released on PyPI; no `PIL.ImageMath` usage or untrusted TIFF decoding in this repository).
- Upgraded pinned Actions to Node.js 24 releases (`actions/checkout@v7.0.1`, `actions/upload-artifact@v7.0.2`, `actions/setup-python@v7.1.0`) and configured Dependabot to ignore `mcp` semver-major updates (PR #7 and follow-up).
- Updated locked dependencies including `pypdf 7.3.1`, `biopython 1.89`, `playwright 1.66.1`, `tqdm 4.70.2`, and `urllib3 2.8.1` (PRs #6–#11).
- Expanded V10 dynamic message localization with 95 additional matching bilingual keys (1,399 total) without changing protocol keys, route IDs, or persisted values (PR #11).
- Added synthetic offline test suites for search capability diagnostics (`tests/test_search_diagnostics.py`) and independent statistical reference/unit invariants (`tests/test_reference_cases.py`).
- Added an owner-review source candidate workflow, inventory, secret checks, dependency lock and SBOM instructions.
- Added V10 browser language detection, persistent language selection, localized navigation and selected workbench labels.
- Added bilingual installation, user and developer documentation.
- Added GitHub workflow drafts and contribution policies.
- Preserved existing statistical models and user workflows. Historical release identities are recorded in the original workspace documentation.
