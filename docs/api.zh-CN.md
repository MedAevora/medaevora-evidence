# API 使用

[English API documentation](api.md) · [OpenAPI 快照](openapi.json)

运行中的 FastAPI 应用提供 `/openapi.json`。如设置了访问令牌，可用 Authorization Bearer、`X-MedAevora-Evidence-Token` 或兼容的 `X-MetaSearch-Token`。令牌放在本地安全配置中。

| 操作 | 接口 |
| --- | --- |
| 健康及认证状态 | GET /api/health、GET /api/auth/status |
| 路线与指标 | GET /api/v10/routes |
| 列出、建立和读取课题 | GET 或 POST /api/v10/projects（`?archived=1` 查看回收站）、GET /api/v10/projects/{pid} |
| 重命名、移入回收站、恢复或彻底删除 | POST /api/v10/projects/{pid}/rename、/archive、/unarchive；DELETE /api/v10/projects/{pid}（仅限回收站内课题） |
| 暂存导入 | POST /api/v10/projects/{pid}/imports（multipart） |
| 保存研究方案和检索式 | POST /api/v10/projects/{pid}/protocol/versions |
| 工作流任务 | POST /api/v10/projects/{pid}/workflow-jobs、GET /api/v10/jobs/{jid}、POST /api/v10/jobs/{jid}/{action} |
| 校验与统计 | POST /api/v10/analyses/{aid}/validate 和 /runs |
| 复核与导出 | POST /api/v10/projects/{pid}/review/confirm 和 /export |

更新请求须包含当前课题版本 `rev`。遇到 HTTP 409 时，重新读取课题并核对本地修改再提交。语言切换不修改 API 字段、数据枚举或导入文献。任务和错误的历史文案可能为中文，自动化按 HTTP 状态和结构化字段处理。支持的 AI 路径可指定 `output_language` 为 `auto`、`en-US` 或 `zh-CN`，它只控制解释性文字。搜索式、原文引语和结构化字段保留原语种及格式。
