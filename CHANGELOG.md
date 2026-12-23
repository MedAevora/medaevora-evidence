# Changelog

## Unreleased (Candidate · current package version `8.7.0rc10+r2.pilot`)

### Highlights
- **Publication-grade visualizations** (`PR #13`, `PR #20`): redesigned the forest plot and all remaining V10 figures (`regression`, `funnel`, `sroc`, `paired`, `network`, `ranking`, `league`, PRISMA 2020 `flow`, and risk-of-bias `appraisal`) with cohesive journal styling, exact figure-space layout (zero clipping in English and Chinese), and a refreshed 2× Retina `docs/studio-demo.png` showing the complete synthetic pairwise forest plot. Statistical calculations, scales, and intervals are unchanged.
- **Structured job status message codes** (`PR #21`): added strictly typed `medaevora_evidence/v10/messages.py` and wired `{code, params}` payloads into `jobs.log_job()` and `jobs.get()` while retaining legacy `message` strings and SQLite schemas for full backward compatibility.
- **Frontend modularization** (`PR #21`): split `medaevora_evidence/v10/static/studio.js` (3,866 lines) into 5 focused classic-script modules (`studio-core.js`, `studio-evidence.js`, `studio-search.js`, `studio-jobs.js`, and a slim 1,832-line `studio.js`) with zero build step; updated `studio-jobs.js` to prefer structured message codes with legacy regex fallback.
- **Cleaner repository layout** (`PR #13`, `PR #21`): kept only `requirements.txt` at the repository root and moved the 6 auxiliary files (`ci-bootstrap.txt`, `dev.txt`, `lock.txt`, `mcp.txt`, `search-optional.txt`, `statistics.txt`) into `requirements/`. Deduplicated Dependabot configuration back to `directory: /` and ignored `mcp` semver-major updates (`v2` renamed `FastMCP`).
- **Expanded internationalization and tests** (`PR #11`, `PR #12`, `PR #21`): added 95 matching bilingual V10 keys (1,399 total) without altering protocol keys or route IDs; added synthetic offline suites `tests/test_search_diagnostics.py`, `tests/test_reference_cases.py`, and `tests/test_job_messages.py` and enrolled them in CI, `readiness.py`, and `MANIFEST.in`.

### CI, Security & Dependencies
- Restored candidate CI with a required `Candidate checks passed` gate, hash-pinned `pip` bootstrap, and qualified SQLite project sorting (`PR #6`).
- Upgraded pinned GitHub Actions to Node.js 24 releases (`actions/checkout@v7.0.1`, `actions/upload-artifact@v7.0.2`, `actions/setup-python@v7.1.0`), eliminating Node.js 20 deprecation warnings (`PR #7`, `PR #12`).
- Decoupled `test-macos` from `Candidate checks passed` while GitHub-hosted macOS arm64 capacity is starved; macOS CI remains visible on every PR/push/dispatch (`PR #6`).
- Updated locked dependencies across `PR #6`–`PR #22`: `biopython 1.89`, `opentelemetry-api 1.46.2`, `playwright 1.66.1`, `pyparsing 3.3.4`, `pypdf 7.4.2`, `tqdm 4.70.2`, and `urllib3 2.8.1` (resolving Dependabot `CVE-2025-68463` on `biopython`).
- Aligned `Dockerfile` base image and pinned Playwright package to `mcr.microsoft.com/playwright/python:v1.66.1-noble` and `playwright==1.66.1` to match `requirements.txt` and `requirements/lock.txt`.
- Added a narrow, temporary `pip-audit` exception for `CVE-2026-137940` (`pillow==13.0.0`, fix `13.1.0` not yet released on PyPI; no `PIL.ImageMath` usage or untrusted TIFF decoding in this repository).

### Known Limitations & Owner-Review Items
- Final public version number and open-source/distribution license (`LICENSE` currently carries non-commercial research terms; policy status `policy-pending`) require owner approval before creating a public GitHub Release.
- Re-add `test-macos` to `required.needs` once GitHub-hosted macOS capacity stabilizes, and remove `--ignore-vuln CVE-2026-137940` once `pillow>=13.1.0` ships to PyPI.

### Earlier Baseline Highlights
- Added an owner-review source candidate workflow, inventory, secret checks, dependency lock and SBOM instructions.
- Added V10 browser language detection, persistent language selection, localized navigation and selected workbench labels.
- Added bilingual installation, user and developer documentation.
- Added GitHub workflow drafts and contribution policies.
- Preserved existing statistical models and user workflows. Historical release identities are recorded in the original workspace documentation.
