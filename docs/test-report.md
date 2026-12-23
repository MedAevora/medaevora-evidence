# Local verification

| Check | Environment | Observed result |
|---|---|---|
| Before changes, complete workspace suite | macOS arm64, Python 3.12 | 1,167 run, 7 skipped, exit zero |
| After initial changes, complete workspace suite | macOS arm64, Python 3.12 | 1,167 run, 7 skipped, exit zero |
| Studio V9 and V10 after output localization | macOS arm64, Python 3.12 | 63 run, exit zero |
| Studio coverage | Clean locked Python environment, 63 tests | 35% line coverage across all historical metasearch modules. This suite does not execute the full history. |
| Browser workflows | Local Playwright Chromium | Seven analysis routes produced and verified output bundles. A synthetic 17-source search workflow passed. |
| Locale browser smoke | Local Playwright Chromium | Detection, switching, persistence and catalog failure fallback passed. |
| Plot language | Local R-independent pairwise model | English and Chinese forest plots contained the expected pooled-effect labels. |
| Container | Local Compose parser | Syntax validated using a dummy local token. Docker daemon unavailable. |
| Maintenance & candidate refresh (2026-12-22 / 2026-12-23) | macOS arm64, Python 3.12.14, R 4.3.0 | 78/78 unit tests passed after `requirements/` consolidation and forest plot upgrade (`PR #13`); `test_v10_studio.py` (55/55) and `test_job_messages.py` (4/4) passed after upgrading all remaining figures (`PR #20`) and splitting `studio.js` into 5 modules (`PR #21`); 7-route R reference checks passed (`validate_studio_v10.py`); all 300 DPI figure previews inspected with zero clipping; `renv.lock` verified (70/70 packages hashed); bilingual `smoke_studio_v10.py` and `smoke_i18n.py` passed; 1,399 matching locale keys; `mypy --strict` (3 files), `ruff`, `readiness.py verify` (252 files), and `node --check` (7 JS files) passed. |
| External integrations | Provider APIs, GitHub runners and Windows | Provider APIs not exercised locally. GitHub Actions Ubuntu 3.10, Ubuntu 3.12, Windows 3.12, and `security` pass; hosted `macos-latest` experienced capacity-starvation cancellations (kept visible, non-gating). |

Test runs use synthetic fixtures and temporary workspaces. Simulated search workflows verify application behavior and do not validate live database access. The local build retains the historical package version. The owner decides the public version after reviewing the candidate.
