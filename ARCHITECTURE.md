# Architecture

| Layer | Main implementation | Contract |
|---|---|---|
| CLI and launchers | medaevora_evidence root CLI, medaevora_evidence.v9.cli, scripts | Existing CLI dispatch and desktop launchers |
| HTTP and browser | medaevora_evidence.v9.web, medaevora_evidence.v10.web, versioned static assets | Provider settings at /settings, V10 at / and /studio, versioned API under /api/v10 |
| Evidence | v10.evidence, v10.workflow, v10.jobs, v9 connectors | Import, stage, deduplicate and stage-specific human decisions |
| Persistence | v10.store and V9 workspace configuration | SQLite revisions, durable job state and attachment references |
| Computation | v10.statistics, older reusable statistical engines and R workers | Route and metric validation, assumptions, effect estimates and diagnostics |
| Outputs | v10.figures and v10.export | Figures, source metadata, audit workbook and bundle manifest |

Project mutations carry the current revision. Jobs process versioned input and reports retain study identity, provenance and explicit decisions. Evidence stays in the configured workspace. The V10 frontend uses static HTML, JavaScript and CSS. Its dictionary layer translates display labels while retaining stable identifiers in requests and forms.

Keep changes inside the relevant boundary. Connector failure does not imply zero search hits. A validated numeric match and a located quotation support review but do not establish that the effect belongs to the correct study, subgroup or time point. Statistical computation does not depend on AI opinion text.

V9 integration exposes a broad historical compatibility surface and much of the workbench is client-rendered in one script. The main maintenance risks are externally changing site selectors, dynamic user messages, statistical dependency variation and limited history provenance. See the release report for verification scope.
