# Local source security audit

Scope covers source, configuration, fixtures, existing audit outputs and research materials in the workspace. Virtual environments and caches are handled separately. The scanner records filenames, locations and rule names. It suppresses matched values. Scanning does not inspect the user's credential store, remote infrastructure or unavailable Git history.

Historical test fixtures contain credential-shaped URL literals. The Studio masking test now uses an explicit dummy value. The review archive excludes historical tests and outputs that are outside the reviewed candidate, along with local settings, caches, profile folders and real research materials. Verify the archived allowlist and the contents before any repository becomes public.

The clean dependency advisory scan completed for 60 Python packages and returned zero known advisories in the configured advisory source at scan time. Bandit found no high-confidence, high-severity results in the scanned Python sources. Both checks are bounded by the scanner rules, installed environment, data freshness and configured severity.

Container build context is allowlisted and Compose binds to loopback with a required token. The Docker daemon was unavailable locally. Native bind, configuration syntax and clean startup were verified separately. The candidate does not establish isolation for a remotely deployed shared multi-user service.
