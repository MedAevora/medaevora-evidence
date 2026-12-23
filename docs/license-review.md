# License compatibility review

On **2026-12-23**, the project owner approved dual-licensing **MedAevora Evidence** under **`MIT OR Apache-2.0`** (SPDX expression: `MIT OR Apache-2.0`). See [`LICENSE`](../LICENSE), [`LICENSE-MIT`](../LICENSE-MIT), and [`LICENSE-APACHE`](../LICENSE-APACHE). Both licenses are OSI-approved, allowing downstream users and contributors to adopt the project under either MIT terms or Apache-2.0 terms (including Apache-2.0's explicit patent grant). [Open Source Definition](https://opensource.org/definition-annotated)

| Boundary | Status / Obligations |
| --- | --- |
| Project first-party source code | Dual-licensed `MIT OR Apache-2.0` (`LICENSE`, `LICENSE-MIT`, `LICENSE-APACHE`). |
| Python runtime dependencies | Installed from upstream PyPI packages (`requirements/lock.txt`). Inspect the CycloneDX SBOM and `license-check.json` artifact produced by CI. |
| R packages (`renv.lock`) | Installed separately from CRAN/Bioconductor; review GPL/LGPL/MIT obligations before redistributing bundled R binaries or container images. |
| Chromium & OS base image | Separately licensed in Playwright/Ubuntu container layers; review before distributing prebuilt images. |
| Third-party data providers & papers | Governed by database licenses, subscription agreements, and publisher terms independently of project code. |

The clean Python inventory contains 61 validated metadata entries including the local wheel, and 23 omit a machine-readable SPDX expression. It records MPL-2.0 evidence for `certifi` and MPL-2.0 plus MIT evidence for `tqdm`. Inspect their distribution notices and file-level obligations before redistributing a wheelhouse. No blanket third-party license clearance is asserted.
