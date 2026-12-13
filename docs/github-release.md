# GitHub release operations

1. Locate and audit the canonical repository, including history and tags. Review who owns the original code and whether each included fixture and asset can be redistributed.
2. Resolve license and naming approval with the owner. Verify the contents of the source candidate, package metadata, dependency licenses and SBOM. Keep historical research records, host settings and secrets in their private locations.
3. In an owner-approved repository, configure main with pull requests, one independent approval, required test and security jobs, and resolution of conversations. Block force pushes and deletion. Confirm the CODEOWNERS handle and permissions before requiring its review.
4. Enable private vulnerability reporting, secret scanning and push protection where available. Configure GitHub CodeQL default setup for Python and JavaScript when eligible. Verify that its availability matches repository visibility and the account plan.
5. Run the candidate workflow and download the review bundle. Verify the manifest and clean-install results. Check dependency and license decisions on each material change. Inspect untrusted PRs using read-only workflow permissions and no deployment secrets.
6. After owner approval, assign the approved version and create the release from that exact commit. Verify checksums and attach the owner-approved source, wheel and software bill of materials. Release notes state the tested platforms and known limitations.

Workflows in this snapshot create test and review artifacts using read permissions. They require no publishing credentials. [GitHub CodeQL setup](https://docs.github.com/en/code-security/how-tos/find-and-fix-code-vulnerabilities/configure-code-scanning/configure-code-scanning)
