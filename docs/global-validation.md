# Global readiness and validation

MedAevora Evidence uses a canonical Python namespace and a compatibility package pointing to the same runtime modules. The workbench reuses the existing SQLite schema, settings format, project revisions, evidence provenance and statistics. See the exact legacy identifiers in the migration guide. [Migration](../MIGRATION.md)

English is the default locale when neither the saved preference nor browser language matches. Both web entry points share the locale preference. The workbench offers independent selections for UI labels, applicable AI prose and common figure/export labels. The root opens V10, and provider configuration lives at /settings. Dynamic provider responses, historical screens, some workflow messages, backend diagnostics and sections of reports remain in their original language. [Terminology](evidence-terminology.md) · [AI prompt policy](ai-language.md)

The owner-review candidate is tested with a clean Python environment. Offline fixtures cover the seven analysis routes and staged search/import. These fixtures do not establish external database recall, model accuracy or a new clinical validation. The standalone global readiness report in the maintenance workspace contains the run log summaries, exact artifact checksums and remaining release conditions.

The archive is for local owner review. Public distribution, final licensing, remote uploads and changes to repository visibility require owner approval.

## V10 localization follow-up

The application opens V10 from the root. The settings page reuses the existing configuration controls for providers and the persistent browser. The former V9 workbench navigation is hidden. The compatibility API and connector modules remain available to V10 and existing integrations.

The V10 catalogs cover the reviewed error messages, job events, retrieval results, upload feedback, route examples and bias-assessment domain labels. The CLI inherits the terminal locale for enrolled messages. Set MEDAEVORA_EVIDENCE_LOCALE to en-US or zh-CN to override it. Older command-specific prompts and upstream diagnostics may still appear in their original language.

The HTML summary and the workbook's localized display sheets use the selected output language. Original workbook sheets and column identifiers, structured JSON, study labels, numerical data and evidence quotations are preserved.

Run `python scripts/smoke_studio_v10.py --locale en-US` and the corresponding zh-CN command to verify each language. Each run exercises seven route-specific analysis exports and an offline 17-source search and screening fixture. These runs use existing route example data and synthetic connector responses. They do not test live database access or validate any real paper.
