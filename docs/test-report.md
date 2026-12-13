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
| External integrations | Provider APIs, GitHub runners and Windows | Not exercised by this local verification. |

Test runs use synthetic fixtures and temporary workspaces. Simulated search workflows verify application behavior and do not validate live database access. The local build retains the historical package version. The owner decides the public version after reviewing the candidate.
