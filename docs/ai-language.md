# AI output language and prompt verification

V10's optional output-language policy changes the language of free-form prose in structured prompts. Auto mode inspects the saved research question (or the title if the question is blank). Questions containing Han characters default to Simplified Chinese. Explicitly select English or Simplified Chinese for mixed-language questions. Browser interface locale, AI output language and figure/export locale are separate preferences.

| Version | Behavior |
| --- | --- |
| `v10-legacy` | Existing structured prompts and Chinese base instructions when callers omit the language preference |
| `v10-language-1` | English JSON and provenance instructions plus an explicit destination language for prose. Stage instructions retain established eligibility, extraction and quotation rules. |

Route suggestions, compatible science prompts in V10 jobs and explicit protocol drafting accept the policy. Database-native query generation retains established source-specific templates, operator conventions and script behavior. External models still receive eligible full text only after project-level approval for the active provider and model.

Job options record the selected language and the job records the prompt policy version. The workspace retains options and results. Avoid adding raw prompt payloads, secrets or full texts to developer logs. Mock regression tests verify locale resolution, JSON structure, verbatim quotations and original field names. A live comparison with MiniMax-M3.1-Flash tested one fictional adult diagnostic report in legacy and English modes. Both eligibility decisions matched the fixture and both extractions recovered the six-month 2×2 table with a verifiable page-4 quotation. This small check is not a general model-quality estimate. A comparative live benchmark across endpoints and research routes requires approved public fixtures, a configured provider and human research review.

## 中文说明

工作台的 AI 输出语言独立于界面和图表语言。「自动」读取已保存的研究问题，空时改用课题名，含汉字时选择简体中文。混合语言研究可明确选择英文或中文。设置只控制支持任务中的解释性文字，题录、逐字引语、数据库检索式、字段键、分类代码和统计口径保留原值。任务保留语言和提示词策略版本。Mock 回归覆盖结构与引文约束，科研准确性仍需以授权资料和真实模型对照验证。
