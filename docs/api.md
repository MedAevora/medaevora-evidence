# API

[简体中文 API 文档](api.zh-CN.md)

FastAPI provides the schema at /openapi.json on the running instance. A configured access token may be required. For automation use an Authorization bearer token or X-MedAevora-Evidence-Token (X-MetaSearch-Token remains supported) and keep it outside notebooks and shell history. [Schema snapshot](openapi.json)

| Operation | Endpoint |
|---|---|
| Health and auth status | GET /api/health, GET /api/auth/status |
| Route and metric registry | GET /api/v10/routes |
| List or create projects | GET or POST /api/v10/projects (`?archived=1` for Trash) |
| Rename, move to trash, restore, or permanently delete | POST /api/v10/projects/{pid}/rename, /archive, /unarchive; DELETE /api/v10/projects/{pid} (trash only) |
| Read project | GET /api/v10/projects/{pid} |
| Stage imports | POST /api/v10/projects/{pid}/imports, multipart |
| Set protocol and query revisions | POST /api/v10/projects/{pid}/protocol/versions |
| Start, poll or control a workflow job | POST /api/v10/projects/{pid}/workflow-jobs, GET /api/v10/jobs/{jid}, POST /api/v10/jobs/{jid}/{action} |
| Validate and fit an analysis | POST /api/v10/analyses/{aid}/validate and /runs |
| Review and export | POST /api/v10/projects/{pid}/review/confirm and /export |

Include the current project revision in mutations. Refresh on a conflict and review unsaved edits before retrying. Error details are display text and may be Chinese. Use HTTP status and endpoint-specific structured fields to drive automated decisions. The English locale does not modify request and response field names.

Supported V10 AI routes accept `output_language` with `auto`, `en-US` or `zh-CN`. For `/autorun`, set it inside `options`. Existing clients may omit it to retain the legacy policy. [AI language behavior](ai-language.md)
