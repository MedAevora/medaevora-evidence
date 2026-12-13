# Engineering instructions

MedAevora Evidence is the product name for the MetaSearch Studio evidence synthesis workbench. Follow docs/medaevora-brand.md for all new user and engineering surfaces. Keep V10, V9 and supported legacy entry points compatible. Treat Chinese protocol keys, outcome fields, column names, route IDs and persisted values as data contracts. Use English identifiers and developer-facing diagnostic codes for new code. Translate presentation strings at their rendering boundary and use English as the default locale for unsupported browser languages.

- Read ARCHITECTURE.md and the relevant usage and API documentation before changing a workflow.
- Add small, reviewable patches. Retain behavior unless the issue requires changing it. Preserve data migrations and analysis revisions.
- Use synthetic or explicitly redistributable fixtures. Keep local projects, research exports, captured sessions, raw provider responses, credentials and unpublished records out of commits, prompts, logs and artifacts.
- Validate with focused tests, then run the appropriate regression suite. Report commands, environment, skips and failures. Test effect scales, intervals and analytical units when touching calculations.
- For locale changes update both dictionaries. Keep terminology verifiable and avoid changing imported content or saved project schemas.
- Require human review for clinical decision logic, research methods, authentication, secret handling, data migration and releases.
- Public distribution, licensing changes, remote pushes and public repository settings require the owner’s approval.
- Run the candidate inventory and scan before distribution. Keep an independent copy and review manifests before promoting artifacts.

See docs/ai-maintenance.md for review gates and templates.
