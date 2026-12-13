# License compatibility review

The current LICENSE reserves ownership and prohibits commercial use. This restriction means the current terms do not qualify as an OSI open-source license. The existing file remains in the candidate until the owner selects a policy and confirms the right to relicense each contribution. [Open Source Definition](https://opensource.org/definition-annotated)

| Candidate | Appropriate when | Items to verify |
|---|---|---|
| MIT | The owner wants broad downstream use with attribution | Preserve upstream notices and authority to relicense. Evaluate patent treatment. |
| Apache-2.0 | The owner wants a permissive model and an explicit patent grant | Review NOTICE obligations, attribution and compatibility of any redistributed or combined copyleft code. |
| GPL-3.0-only | The owner wants distributed derivatives to remain under reciprocal terms | Review combination and redistribution across Python and R integrations, plus all third-party offers and notices. |
| Current non-commercial terms | The owner wants to retain non-commercial restrictions | Describe the project as source-available only after obtaining permission to publish it. |

Python packages are installed from upstream. Biopython license copies and the historical procurement manifest are present. Install-time, wheel, R and container dependency boundaries differ. Use the Python CycloneDX SBOM as package inventory, and record missing SPDX expressions using installed notices. R, base image packages and Chromium need separate redistribution review before shipping images. Data-provider licenses, model terms, unpublished projects and article rights need independent assessment. Synthetic CSV examples are staged for owner review, with no external clinical study dataset included.

No blanket license compatibility clearance is asserted. Approval requires an owner decision and a review of exact dependencies and contents for each approved deliverable. A requirements lock records dependencies and hashes. The candidate CI produces a license-evidence inventory and vulnerability scan. A deny or allow policy requires the owner's selected license and a documented interpretation of distribution boundaries.

The clean Python inventory contains 61 validated metadata entries including the local wheel, and 23 omit a machine-readable SPDX expression. It records MPL-2.0 evidence for certifi and MPL-2.0 plus MIT evidence for tqdm. Inspect their distribution notices and file-level obligations before distributing a wheelhouse. This inventory does not cover the OS, Chromium or R packages separately installed in a Docker image.
