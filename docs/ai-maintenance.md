# AI-assisted maintenance

Codex, Claude Code and other agents use AGENTS.md as shared engineering guidance. Attach the current release scope and evidence boundaries to each task. External prompts use sanitized reproductions and the minimum necessary context.

1. Triage the issue with a reproducible symptom, affected route, likely module and uncertainty.
2. Break it into a bounded patch, affected interfaces, tests and a rollback path.
3. Review code and domain assumptions separately. Annotate tests executed, coverage and evidence not yet verified.
4. Update the usage guide, API snapshot, locale catalogs and changelog where the change affects them.
5. For scientific methods, clinical risk, security, access, migration or release, require documented human review before merging.

Agents may draft PR text and release notes for review. Owner approval controls remote changes and publication.
