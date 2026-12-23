<a id="top"></a>

<div align="center">

<img src="docs/showcase/hero-banner.png" alt="MedAevora Evidence — Open Intelligence for Medicine & Science" width="100%" />

<h3>🧬 从一个临床问题出发，直达期刊级循证出图 &nbsp;·&nbsp; Question to Publication-Ready Evidence</h3>
<p><strong>既可全自动一路跑通，也可随时人工介入把关</strong> &nbsp;·&nbsp; <em>Full-Auto Pipeline or Human-in-the-Loop</em></p>
<p><strong>创始人：</strong>Bin Li, MD, PhD &nbsp;·&nbsp; <strong>所属组织：</strong><a href="https://github.com/MedAevora">MedAevora</a> &nbsp;·&nbsp; <em>Open Intelligence for Medicine &amp; Science</em></p>

<p>
  <a href="https://github.com/MedAevora/medaevora-evidence/actions/workflows/ci.yml"><img src="https://github.com/MedAevora/medaevora-evidence/actions/workflows/ci.yml/badge.svg" alt="CI Status" /></a>
  <img src="https://img.shields.io/badge/version-1.0.0rc1-0284C7?style=flat-square&logo=semanticrelease&logoColor=white" alt="Version" />
  <img src="https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/R_Engine-4.3%2B_%E5%8F%AF%E9%80%89-276DC3?style=flat-square&logo=r&logoColor=white" alt="R Engine" />
  <img src="https://img.shields.io/badge/%E7%95%8C%E9%9D%A2-English%20%7C%20%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-059669?style=flat-square" alt="双语界面" />
  <img src="https://img.shields.io/badge/%E5%88%86%E6%9E%90%E8%B7%AF%E7%BA%BF-7_%E5%A4%A7%E5%BE%AA%E8%AF%81%E8%B7%AF%E7%BA%BF-0EA5E9?style=flat-square" alt="7 大循证路线" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/%E8%AE%B8%E5%8F%AF%E8%AF%81-MIT%20OR%20Apache--2.0-059669?style=flat-square" alt="许可证" /></a>
</p>

<p>
  <img src="https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/SQLite-%E7%89%88%E6%9C%AC%E6%BA%AF%E6%BA%90-003B57?style=flat-square&logo=sqlite&logoColor=white" alt="SQLite" />
  <img src="https://img.shields.io/badge/Playwright-Chromium-2EAD33?style=flat-square&logo=playwright&logoColor=white" alt="Playwright" />
  <img src="https://img.shields.io/badge/Matplotlib-%E6%9C%9F%E5%88%8A%E7%BA%A7%E5%87%BA%E5%9B%BE-11557C?style=flat-square" alt="Matplotlib" />
  <img src="https://img.shields.io/badge/Docker-%E5%8F%AF%E9%80%89-2496ED?style=flat-square&logo=docker&logoColor=white" alt="Docker" />
</p>

<p>
  <a href="README.md">🇬🇧 English Home</a> &nbsp;·&nbsp;
  <a href="#highlights">✨ 核心亮点</a> &nbsp;·&nbsp;
  <a href="#gallery">🖼️ 双语图库</a> &nbsp;·&nbsp;
  <a href="#routes">🧭 七大路线</a> &nbsp;·&nbsp;
  <a href="#quickstart">🚀 快速开始</a> &nbsp;·&nbsp;
  <a href="#architecture">🏗️ 架构验证</a> &nbsp;·&nbsp;
  <a href="#docs">📚 文档中心</a> &nbsp;·&nbsp;
  <a href="#ecosystem">🌐 生态矩阵</a>
</p>

</div>

---

> [!IMPORTANT]
> **提出一个临床研究问题，即可完成可追溯的循证医学分析与期刊级出图。**
> **MedAevora Evidence** 将研究方案设计、多库检索、去重筛选、摘要联网补全与 AI 复筛、偏倚风险评价、数据提取、Python/R 统计建模、SQLite 版本溯源及 PRISMA/期刊级图表整合进同一个**本地优先工作台**。支持**全自动一路推进直达出图**，也支持在任意环节**人工随时介入复核**——所有待决条目集中置顶，决策权始终掌握在研究者手中。

```mermaid
flowchart LR
    Q["1. 提出临床问题\n与研究方案"] --> S["2. 多库文献检索\n或导入题录 / PDF / CSV"]
    S --> D["3. 智能去重\n自动归档 + 待决置顶"]
    D --> C["4. AI 初筛\n+ 联网补全复筛"]
    C --> E["5. 数据提取\n与偏倚风险评价"]
    E --> M["6. Python / R\n七大循证分析路线"]
    M --> F["7. PRISMA 与期刊级\n高清图表 + 留痕包"]
```

<table width="100%">
  <tr>
    <th width="50%">⚡ 全自动模式 · 一路直达出图</th>
    <th width="50%">🧑‍⚕️ 人工介入模式 · 关键节点精准把关</th>
  </tr>
  <tr>
    <td valign="top">
      输入研究问题（或直接导入题录、PDF、Excel/CSV），系统自动串联方案建项、检索去重、高置信度筛选采纳、七大循证路线建模以及 SVG/PDF/高清 PNG 导出，全程生成不可变 SQLite 溯源记录。
    </td>
    <td valign="top">
      任意环节均可暂停接管。第 5 步待决去重对与第 6 步不确定文献自动集中置顶；遇到摘要不全无法判断时，可一键点击 <strong>AI 联网补全并复筛</strong>（PubMed / Europe PMC / OpenAlex / Crossref），先补证据再由你拍板。
    </td>
  </tr>
</table>

<table width="100%">
  <tr>
    <td width="33%" valign="top">
      <h4>🔬 从研究问题出发</h4>
      一句话启动临床问题，选定七大循证分析路线，完成检索建库与全程留痕分析直至出图。
    </td>
    <td width="33%" valign="top">
      <h4>📚 从题录或 PDF 出发</h4>
      批量导入与分组去重，聚焦待手动判断文献，支持联网补全摘要与可溯源字段提取。
    </td>
    <td width="33%" valign="top">
      <h4>📊 从 Excel / CSV 出发</h4>
      导入整理好的统计表格，自动校验分析单位与效应方向，一键完成 Python/R 拟合与导出。
    </td>
  </tr>
</table>

<a id="gallery"></a>

## 🖼️ 双语界面与科研出图展示 · Visual Showcase

<sub>以下全部界面截图与科研图表均由本系统基于合成数据（<code>examples/v10/</code>）直接导出，不含任何真实患者数据或外部商业凭据。</sub>

### 🖥️ V10 工作台实拍（2× Retina · 英文 + 简体中文）

<table width="100%">
  <tr>
    <th width="50%">🇬🇧 English Workbench · Pairwise Forest Plot</th>
    <th width="50%">🇨🇳 简体中文工作台 · 两两比较森林图</th>
  </tr>
  <tr>
    <td align="center"><img src="docs/studio-demo.png" alt="English V10 Workbench with synthetic pairwise forest plot" width="100%" /></td>
    <td align="center"><img src="docs/showcase/studio-workbench-zh.png" alt="简体中文 V10 工作台与合成两两比较森林图" width="100%" /></td>
  </tr>
  <tr>
    <td align="center"><sub>REML · modified HK · <code>I² = 49.8%</code> · <code>95% PI</code> · 完整双语侧边栏</sub></td>
    <td align="center"><sub>REML · modified HK · <code>I² = 19.9%</code> · <code>95% 预测区间</code> · 完整流程留痕</sub></td>
  </tr>
</table>

### 🕸️ 网状 Meta 分析 · Network Meta-Analysis (Route B)

<table width="100%">
  <tr>
    <th width="50%">🇬🇧 Evidence Network Geometry (EN)</th>
    <th width="50%">🇨🇳 P-score 干预措施排序图（中文）</th>
  </tr>
  <tr>
    <td align="center"><img src="docs/showcase/network-nma-en.png" alt="Synthetic NMA network geometry in English" width="100%" /></td>
    <td align="center"><img src="docs/showcase/ranking-p-scores-zh.png" alt="合成网状 Meta P-score 排序图（中文）" width="100%" /></td>
  </tr>
</table>

### 🎯 诊断试验准确性 · Diagnostic Test Accuracy (Route C)

<table width="100%">
  <tr>
    <th width="50%">🇬🇧 Bivariate SROC Curve (EN)</th>
    <th width="50%">🇨🇳 配对敏感度 / 特异度森林图（中文）</th>
  </tr>
  <tr>
    <td align="center"><img src="docs/showcase/sroc-diagnostic-en.png" alt="Synthetic bivariate SROC curve in English" width="100%" /></td>
    <td align="center"><img src="docs/showcase/paired-forest-zh.png" alt="合成诊断准确性配对森林图（中文）" width="100%" /></td>
  </tr>
</table>

### 📈 发表偏倚与异质性溯源 · Bias & Heterogeneity

<table width="100%">
  <tr>
    <th width="50%">🇬🇧 Publication Bias Funnel Plot (EN)</th>
    <th width="50%">🇨🇳 Meta 回归气泡图（中文）</th>
  </tr>
  <tr>
    <td align="center"><img src="docs/showcase/funnel-bias-en.png" alt="Synthetic funnel plot in English" width="100%" /></td>
    <td align="center"><img src="docs/showcase/regression-bubble-zh.png" alt="合成 Meta 回归气泡图（中文）" width="100%" /></td>
  </tr>
</table>

### 🔀 PRISMA 2020 研究筛选流程图（双语导出）

<table width="100%">
  <tr>
    <th width="50%">🇬🇧 PRISMA 2020 Flow (English)</th>
    <th width="50%">🇨🇳 PRISMA 2020 流程图（中文）</th>
  </tr>
  <tr>
    <td align="center"><img src="docs/showcase/prisma-flow-en.png" alt="Synthetic PRISMA 2020 flow diagram in English" width="100%" /></td>
    <td align="center"><img src="docs/showcase/prisma-flow-zh.png" alt="合成 PRISMA 2020 研究筛选流程图（中文）" width="100%" /></td>
  </tr>
</table>

### 🎨 联赛热力图与偏倚风险交通灯矩阵

<table width="100%">
  <tr>
    <th width="50%">🇬🇧 Network League Heatmap (EN)</th>
    <th width="50%">🇨🇳 RoB 2 偏倚风险评价交通灯矩阵（中文）</th>
  </tr>
  <tr>
    <td align="center"><img src="docs/showcase/league-matrix-en.png" alt="Synthetic network league table heatmap in English" width="100%" /></td>
    <td align="center"><img src="docs/showcase/appraisal-rob-zh.png" alt="合成 RoB 2 偏倚风险评价交通灯矩阵（中文）" width="100%" /></td>
  </tr>
</table>

<a id="highlights"></a>

## ✨ 核心特性亮点 · Highlights

<table width="100%">
  <tr>
    <td width="50%" valign="top">
      <ul>
        <li>🔒 <strong>本地优先、回收站与任务管理</strong> — SQLite 全流程留痕，支持课题重命名、移入回收站、还原、彻底删除以及后台中断任务一键识别与清理。</li>
        <li>🌐 <strong>中英双语一致体验</strong> — 自动识别浏览器语言，V9/V10 共享切换偏好，已覆盖 <strong>1,468</strong> 组双语词条与双语图表。</li>
        <li>📐 <strong>期刊级矢量与高清导出</strong> — 一键导出 SVG、PDF 及 300–1200 DPI PNG/TIFF，布局严密无遮挡裁切。</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <ul>
        <li>🎯 <strong>待人工判断集中队列</strong> — 第 5 步去重与第 6 步初筛自动把存疑条目集中置顶，高置信度项按需展开，大幅降低人工负担。</li>
        <li>🌍 <strong>AI 联网补全并复筛</strong> — 遇到摘要不全时自动检索 PubMed、Europe PMC、OpenAlex 与 Crossref 补全元数据并二次研判，保留历史意见且绝不覆盖人工结论。</li>
        <li>🧪 <strong>严密测试与可重复构建</strong> — 双次构建哈希校验、R 独立复算交叉验证、Playwright 冒烟测试、<code>mypy --strict</code>、<code>bandit</code> 与 <code>pip-audit</code>。</li>
      </ul>
    </td>
  </tr>
</table>

<a id="routes"></a>

## 🧭 七大循证分析路线 · 7 Analysis Routes

| 路线 | 名称 | English Route | 常用效应量与核心图表 | R 环境 |
| :---: | :--- | :--- | :--- | :---: |
| **A** | ⚖️ 两两比较 | Pairwise Meta-Analysis | RR / OR / MD / SMD · 森林图、漏斗图、留一法、亚组与 Meta 回归 | 推荐 |
| **B** | 🕸️ 网状比较 | Network Meta-Analysis | `netmeta` REML · 网络几何图、联赛热力图、P-score 排序、节点分裂 | ✅ 必需 |
| **C** | 🎯 诊断准确性 | Diagnostic Test Accuracy | 双变量二项 GLMM · 配对森林图与条件 SROC 曲线 | ✅ 必需 |
| **D** | 📊 患病率与单组 | Prevalence / Single-Group | GLMM / Freeman-Tukey · 比例森林图与亚组比较 | 可选 |
| **E** | 🔍 病因研究 | Etiology | 校正效应量 · 通用逆方差森林图 | 可选 |
| **F** | 🛡️ 安全性评价 | Safety | 罕见事件 OR / MH · 精确检验与敏感性分析 | 可选 |
| **G** | ⏳ 预后研究 | Prognosis | HR / 生存率 / C-index · 对数尺度森林图 | 可选 |

<sub>外部数据库检索可用性取决于个人账号权限、机构订阅条款与提供方接口。</sub>

<a id="quickstart"></a>

## 🚀 快速开始 · Quick Start

### 🖱️ 免命令行一键启动（推荐）

| 系统 | 双击 / 运行项目根目录下的启动文件 |
| :--- | :--- |
| 🪟 **Windows** | 双击 **`Start-Windows.bat`** |
| 🍎 **macOS** | 双击 **`Start-macOS.command`** |
| 🐧 **Linux** | 双击或运行 **`Start-Linux.sh`** |

<sub>首次启动会自动检查 Python 3.10+、创建 <code>.venv</code>、安装依赖（按 <code>requirements.txt</code> 哈希缓存，后续启动无需重复安装），并自动打开浏览器；若服务已在运行，会直接打开工作台页面而不会报错。</sub>

### 💻 命令行启动（可选）

> macOS 与 Windows 可沿用原有双击启动入口；终端建议使用 **Python 3.12**。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m medaevora_evidence studio serve --host 127.0.0.1 --no-browser
```

启动后打开 👉 **[http://127.0.0.1:8765/studio](http://127.0.0.1:8765/studio)**

1. 创建「两两比较」分析，选择「已有 Excel / CSV」。
2. 导入合成示例表 [`examples/v10/A_synthetic.csv`](examples/v10/A_synthetic.csv)，保存并完成校验。
3. 点击运行主分析，查看森林图、95% 预测区间与导出包（示例流程无需外部模型或数据库凭据）。

<details>
<summary><strong>🐳 可选 Docker 容器化部署（日常本地使用不需要）</strong></summary>

<br />

日常在 Mac / Windows 上直接使用本地 Python 即可，**不强依赖 Docker**。如需隔离的 Linux 容器环境，可直接使用仓库根目录的 [`Dockerfile`](Dockerfile) 与 [`docker-compose.yml`](docker-compose.yml)（已对齐 `mcr.microsoft.com/playwright/python:v1.66.1-noble` 与 `playwright==1.66.1` 并通过 `candidate.yml` 验证）。

```sh
cp .env.example .env
# Edit MEDAEVORA_EVIDENCE_ACCESS_TOKEN in .env before starting
docker compose up --build
```

</details>

<details>
<summary><strong>📐 可选 R 统计环境与浏览器检索依赖</strong></summary>

<br />

- 如需浏览器辅助检索，请执行 `.venv/bin/python -m playwright install chromium`。
- 如需路线 B（`netmeta`）、路线 C（双变量 `glmer`）及 GLMM 模型，请安装 **R ≥ 4.3** 并在工作台「统计环境」中完成配置（`renv.lock` 已锁定并校验 70/70 个 R 包哈希）。
- 详细指引：[中文安装指南](docs/install.zh-CN.md) · [English installation guide](docs/install.md)

</details>

<a id="architecture"></a>

## 🏗️ 系统架构与工程验证 · Architecture & Validation

由 **FastAPI** 提供本地工作台与 API，**SQLite** 持久化研究版本与证据记录，按路线分发的 **Python / R 计算层** 负责校验与建模，配合模块化检索连接器与隔离的 Playwright 会话。

| 检查项 | 状态 | 说明 |
| :--- | :---: | :--- |
| 🐍 多平台测试与安全扫描 | ✅ 通过 | Ubuntu 3.10 / 3.12、Windows 3.12、`ruff`、`mypy --strict`、`bandit`、`pip-audit` |
| 🌐 双语与端到端冒烟 | ✅ 通过 | 1,468 组 EN/ZH 词条一致 · 7 路线 R 交叉复算 · 17 源离线检索冒烟 |
| 📦 候选产物可重复构建 | ✅ 已验证 | 双次构建 SHA-256 完全一致 · 隔离 venv wheel 校验 · Linux 容器 Chromium 校验 |
| 🍎 托管 macOS Runner | ℹ️ 非阻塞 | 保留 CI 可见；因 GitHub 托管 arm64 容量排队暂移出阻塞门禁 |

<sub>详见：[架构说明](ARCHITECTURE.md) · [测试报告](docs/test-report.md) · [验收与发布准备报告](docs/global-validation.md) · [更新日志](CHANGELOG.md)</sub>

<a id="docs"></a>

## 📚 文档中心 · Documentation Hub

| 主题 | 🇨🇳 简体中文 | 🇬🇧 English |
| :--- | :--- | :--- |
| 🔧 安装指南 | [install.zh-CN.md](docs/install.zh-CN.md) | [install.md](docs/install.md) |
| 📖 使用指南 | [usage.zh-CN.md](docs/usage.zh-CN.md) | [usage.md](docs/usage.md) |
| 💻 开发指南 | [development.zh-CN.md](docs/development.zh-CN.md) | [development.md](docs/development.md) |
| 🔌 API 文档 | [api.zh-CN.md](docs/api.zh-CN.md) | [api.md](docs/api.md) |
| 🔄 迁移指南 | [migration.zh-CN.md](docs/migration.zh-CN.md) | [MIGRATION.md](MIGRATION.md) |
| 🏷️ 命名与手册 | [project-handbook.zh-CN.md](docs/project-handbook.zh-CN.md) | [medaevora-brand.md](docs/medaevora-brand.md) |
| 🚀 发布与许可 | [license-review.md](docs/license-review.md) | [github-release.md](docs/github-release.md) |

<a id="ecosystem"></a>

<details>
<summary><strong>🌐 MedAevora 生态项目矩阵</strong></summary>

<br />

| 项目名称 | 仓库名 | 定位 |
| :--- | :--- | :--- |
| MedAevora Omics | `medaevora-omics` | 生物信息分析 |
| **MedAevora Evidence** | **`medaevora-evidence`** | **医学循证与 Meta 分析** |
| MedAevora FollowUp | `medaevora-followup` | 智能肿瘤随访 |
| MedAevora Agents | `medaevora-agents` | 医学智能体与虚拟 MDT |
| MedAevora Skills | `medaevora-skills` | 医学 AI 技能库 |
| MedAevora Bench | `medaevora-bench` | 医学 AI 评测 |
| MedAevora Research | `medaevora-research` | 医学科研自动化 |
| MedAevora Studio | `medaevora-studio` | 医学 AI 综合工作平台 |

详见 [MedAevora 项目命名规范](docs/medaevora-brand.md)。

</details>

## 🤝 贡献与引用 · Contributing & Citing

- 请先阅读 [贡献指南](CONTRIBUTING.md) 与 [工程规范](AGENTS.md)，了解合成测试数据、人工复核门禁与 AI 辅助改动规范。
- 安全漏洞请参照 [SECURITY.md](SECURITY.md) 进行私密报告。
- 发表前请务必人工核对纳排、原始数据、统计设定和图表；引用时请使用 [CITATION.cff](CITATION.cff) 并注明实际提交哈希、分析引擎与路线。

> [!IMPORTANT]
> **预发布里程碑 `1.0.0rc1` · 双重开源许可 `MIT OR Apache-2.0`.** 本项目已按所有者决定采用 [MIT](LICENSE-MIT) 与 [Apache-2.0](LICENSE-APACHE) 双重开源许可（详见 [LICENSE](LICENSE)）。第三方 Python、R、Chromium 与外部数据库仍各自适用其原有协议。[许可证评估](docs/license-review.md) · [更新日志](CHANGELOG.md)

<div align="center">

<sub><strong>MedAevora</strong> · Open Intelligence for Medicine &amp; Science · <a href="#top">⬆️ 返回顶部</a></sub>

</div>
