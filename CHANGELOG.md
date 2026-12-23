# Changelog

## 1.0.0rc1 (2026-12-23) — Milestone Pre-release

First dual-licensed milestone pre-release of **MedAevora Evidence**, transitioning from the pilot series (`8.7.0rc10+r2.pilot`) with synchronized package version, Git tag, and GitHub Release (`1.0.0rc1`).

### Licensing & Metadata
- Switched project license to OSI-approved dual license **`MIT OR Apache-2.0`** ([`LICENSE`](LICENSE), [`LICENSE-MIT`](LICENSE-MIT), [`LICENSE-APACHE`](LICENSE-APACHE)), updated `pyproject.toml`, `CITATION.cff`, `THIRD_PARTY_NOTICES`, `docs/license-policy.json`, `docs/license-review.md`, `MANIFEST.in`, `scripts/readiness.py`, and V9 HTML footers/locale entries.
- Promoted package `__version__` to `1.0.0rc1` (`medaevora_evidence/__init__.py`) and aligned `CITATION.cff`, `README.md`, and `README.zh-CN.md`.

### Bug Fixes & Hardening
- Explicitly bound loop variables (`_row`, `_name`) on callback closures `progress`, `assistance`, and `choose` in `medaevora_evidence/v10/jobs.py` (`B023`).
- Explicitly bound record dictionaries (`_rec`) on helper closures `g` and `first` in `medaevora_evidence/v9/parsers_ext.py` (`B023`).
- Made compatibility re-export `metasearch.__version__` explicit (`F401`).

### Highlights (PR #6–#25)
- **Flagship bilingual homepage & showcase gallery** (`PR #25`): redesigned `README.md` and `README.zh-CN.md` with hero banner, status/tech badges, quick-jump anchors, 7-route matrix, and 13 synthetic English/Chinese screenshots and publication-grade figures (`docs/showcase/`).
- **Publication-grade visualizations** (`PR #13`, `PR #20`): redesigned the forest plot and all remaining V10 figures (`regression`, `funnel`, `sroc`, `paired`, `network`, `ranking`, `league`, PRISMA 2020 `flow`, and risk-of-bias `appraisal`) with cohesive journal styling and zero clipping in English and Chinese.
- **Structured job status message codes** (`PR #21`): added strictly typed `medaevora_evidence/v10/messages.py` and wired `{code, params}` payloads into `jobs.log_job()` and `jobs.get()` while retaining legacy `message` strings and SQLite schemas.
- **Frontend modularization** (`PR #21`): split `medaevora_evidence/v10/static/studio.js` (3,866 lines) into 5 classic-script modules (`studio-core.js`, `studio-evidence.js`, `studio-search.js`, `studio-jobs.js`, and 1,832-line `studio.js`) with zero build step.
- **Cleaner repository layout** (`PR #13`, `PR #21`): consolidated 6 auxiliary `requirements*.txt` files into `requirements/`, keeping only `requirements.txt` at the root; deduplicated Dependabot config back to `directory: /`.
- **Expanded internationalization and tests** (`PR #11`, `PR #12`, `PR #21`): 1,399 matching EN/ZH V10 locale keys; added `tests/test_search_diagnostics.py`, `tests/test_reference_cases.py`, and `tests/test_job_messages.py`.

### CI, Security & Dependencies
- Restored candidate CI with required `Candidate checks passed` gate, hash-pinned `pip` bootstrap, and qualified SQLite project sorting (`PR #6`).
- Upgraded pinned GitHub Actions to Node.js 24 releases (`actions/checkout@v7.0.1`, `actions/upload-artifact@v7.0.2`, `actions/setup-python@v7.1.0`) (`PR #7`, `PR #12`).
- Aligned `Dockerfile` base image and Playwright pin to `mcr.microsoft.com/playwright/python:v1.66.1-noble` and `playwright==1.66.1`, verified via `candidate.yml` (`PR #24`).
- Locked dependency refreshes (`PR #6`–`PR #22`): `biopython 1.89`, `opentelemetry-api 1.46.2`, `playwright 1.66.1`, `pyparsing 3.3.4`, `pypdf 7.4.2`, `tqdm 4.70.2`, and `urllib3 2.8.1` (resolving `CVE-2025-68463`).

### Known Limitations
- Temporary narrow `pip-audit` exception for `CVE-2026-137940` (`pillow==13.0.0`, latest available on PyPI; fix `13.1.0` not yet released; no `PIL.ImageMath` usage or untrusted TIFF decoding in this repository). Remove once `pillow>=13.1.0` ships.
- Hosted `macos-latest` CI remains visible but non-gating while GitHub-hosted macOS arm64 capacity is constrained.

### Earlier Baseline Highlights
- Added an owner-review source candidate workflow, inventory, secret checks, dependency lock and SBOM instructions.
- Added V10 browser language detection, persistent language selection, localized navigation and selected workbench labels.
- Added bilingual installation, user and developer documentation.
- Preserved existing statistical models and user workflows. Historical release identities are recorded in the original workspace documentation.
