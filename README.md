<a id="top"></a>

<div align="center">

<img src="docs/showcase/hero-banner.png" alt="MedAevora Evidence — Open Intelligence for Medicine & Science" width="100%" />

<h3>🧬 From a Single Clinical Question to Journal-Ready Evidence &nbsp;·&nbsp; 从一个临床问题直达期刊级循证出图</h3>
<p><strong>Full-Auto Pipeline or Human-in-the-Loop at Every Step</strong> &nbsp;·&nbsp; <em>全自动流水线 · 随时人工介入复核</em></p>
<p><strong>Founder:</strong> Bin Li, MD, PhD &nbsp;·&nbsp; <strong>Organization:</strong> <a href="https://github.com/MedAevora">MedAevora</a> &nbsp;·&nbsp; <em>Open Intelligence for Medicine &amp; Science</em></p>

<p>
  <a href="https://github.com/MedAevora/medaevora-evidence/actions/workflows/ci.yml"><img src="https://github.com/MedAevora/medaevora-evidence/actions/workflows/ci.yml/badge.svg" alt="CI Status" /></a>
  <img src="https://img.shields.io/badge/version-1.0.0rc1-0284C7?style=flat-square&logo=semanticrelease&logoColor=white" alt="Version" />
  <img src="https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/R_Engine-4.3%2B_Optional-276DC3?style=flat-square&logo=r&logoColor=white" alt="R Engine" />
  <img src="https://img.shields.io/badge/UI-English%20%7C%20%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-059669?style=flat-square" alt="Bilingual UI" />
  <img src="https://img.shields.io/badge/routes-7_Evidence_Routes-0EA5E9?style=flat-square" alt="7 Routes" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT%20OR%20Apache--2.0-059669?style=flat-square" alt="License" /></a>
</p>

<p>
  <img src="https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/SQLite-Revisions-003B57?style=flat-square&logo=sqlite&logoColor=white" alt="SQLite" />
  <img src="https://img.shields.io/badge/Playwright-Chromium-2EAD33?style=flat-square&logo=playwright&logoColor=white" alt="Playwright" />
  <img src="https://img.shields.io/badge/Matplotlib-Publication_Figures-11557C?style=flat-square" alt="Matplotlib" />
  <img src="https://img.shields.io/badge/Docker-Optional-2496ED?style=flat-square&logo=docker&logoColor=white" alt="Docker" />
</p>

<p>
  <a href="README.zh-CN.md">🇨🇳 简体中文主页</a> &nbsp;·&nbsp;
  <a href="#highlights">✨ Highlights</a> &nbsp;·&nbsp;
  <a href="#gallery">🖼️ 图库 Gallery</a> &nbsp;·&nbsp;
  <a href="#routes">🧭 7 Routes</a> &nbsp;·&nbsp;
  <a href="#quickstart">🚀 Quick Start</a> &nbsp;·&nbsp;
  <a href="#architecture">🏗️ Architecture</a> &nbsp;·&nbsp;
  <a href="#docs">📚 Docs</a> &nbsp;·&nbsp;
  <a href="#ecosystem">🌐 Ecosystem</a>
</p>

</div>

---

> [!IMPORTANT]
> **Start with one clinical research question. Finish with traceable statistical analyses and publication-ready figures.**
> **MedAevora Evidence** brings protocol setup, literature search, deduplication, AI-assisted screening with live online abstract enrichment, risk-of-bias appraisal, data extraction, Python/R meta-analysis, immutable SQLite revisions, and PRISMA/journal figures into one **local-first workbench**. Run straight through in **full-auto mode**, or **step in as the researcher at any checkpoint** — every uncertain decision stays grouped for your review and sign-off.

```mermaid
flowchart LR
    Q["1. Clinical Question\n& Protocol"] --> S["2. Multi-Source Search\nor Refs / PDF / CSV"]
    S --> D["3. Smart Dedup\nAuto + Manual Queue"]
    D --> C["4. AI Screen\n+ Online Enrich"]
    C --> E["5. Data Extraction\n& RoB Appraisal"]
    E --> M["6. Python / R\n7 Evidence Routes"]
    M --> F["7. PRISMA & Journal\nFigures + Audit Bundle"]
```

<table width="100%">
  <tr>
    <th width="50%">⚡ Full-Auto Mode · 一路全自动直达出图</th>
    <th width="50%">🧑‍⚕️ Human-in-the-Loop · 随时人工精准介入</th>
  </tr>
  <tr>
    <td valign="top">
      Enter a research question (or drop in refs, PDFs, or Excel/CSV). MedAevora Evidence chains protocol setup, search, high-confidence deduplication, batch screening adoption, statistical fitting across 7 evidence routes, and export of SVG/PDF/DPI-ready figures with full SQLite provenance.
    </td>
    <td valign="top">
      Pause and inspect any step without losing momentum. Ambiguous dedup pairs (Step 5) and uncertain screening records (Step 6) are grouped into a single focused queue — click <strong>AI Online Enrich &amp; Re-screen</strong> (PubMed, Europe PMC, OpenAlex, Crossref) to fill missing abstracts before you make the final call.
    </td>
  </tr>
</table>

<table width="100%">
  <tr>
    <td width="33%" valign="top">
      <h4>🔬 Start from a Question · 从研究问题出发</h4>
      Turn a clinical question into a structured protocol, pick one of 7 analysis routes, query connected sources, and track every checkpoint to final figures.
    </td>
    <td width="33%" valign="top">
      <h4>📚 Start from Refs / PDFs · 从题录或 PDF 出发</h4>
      Stage imports, review grouped dedup candidates, run AI screening with online abstract enrichment, and extract study fields with full audit trails.
    </td>
    <td width="33%" valign="top">
      <h4>📊 Start from Excel / CSV · 从已有表格出发</h4>
      Import curated tables, validate analytical units &amp; effect direction, run Python/R models, and export reproducible publication bundles.
    </td>
  </tr>
</table>

<a id="gallery"></a>

## 🖼️ Visual Showcase · 双语界面与科研出图展示

<sub>Every screenshot and figure below is generated directly by <code>medaevora_evidence</code> using synthetic or repository-redistributable benchmark data (<code>examples/v10/</code>), with zero patient records or live API keys. &nbsp;|&nbsp; 以下全部截图与科研图表均由系统基于合成演示数据直接生成，不含任何真实患者信息。</sub>

### 🖥️ V10 Studio Workbench (2× Retina) · 中英文工作台实拍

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
    <td align="center"><sub>REML · modified HK · <code>I² = 49.8%</code> · <code>95% PI</code> · Sidebar &amp; KPI summary</sub></td>
    <td align="center"><sub>REML · modified HK · <code>I² = 19.9%</code> · <code>95% 预测区间</code> · 全流程留痕</sub></td>
  </tr>
</table>

### 🕸️ Network Meta-Analysis · 网状 Meta 分析 (Route B)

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

### 🎯 Diagnostic Test Accuracy · 诊断试验准确性 (Route C)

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

### 📈 Bias & Heterogeneity Diagnostics · 发表偏倚与异质性溯源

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

### 🔀 PRISMA 2020 Flow Diagrams · 双语研究筛选流程图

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

### 🎨 League Table & Risk-of-Bias Matrix · 联赛热力图与偏倚风险矩阵

<table width="100%">
  <tr>
    <th width="50%">🇬🇧 Network League Heatmap (EN)</th>
    <th width="50%">🇨🇳 RoB 2 偏倚风险交通灯矩阵（中文）</th>
  </tr>
  <tr>
    <td align="center"><img src="docs/showcase/league-matrix-en.png" alt="Synthetic network league table heatmap in English" width="100%" /></td>
    <td align="center"><img src="docs/showcase/appraisal-rob-zh.png" alt="合成 RoB 2 偏倚风险评价交通灯矩阵（中文）" width="100%" /></td>
  </tr>
</table>

<a id="highlights"></a>

## ✨ Highlights · 核心特性亮点

<table width="100%">
  <tr>
    <td width="50%" valign="top">
      <ul>
        <li>🔒 <strong>Local-first, Trash &amp; Job Control</strong> — SQLite revisions, project rename/trash/restore/delete, and live vs. orphaned background job reconciliation.</li>
        <li>🌐 <strong>Bilingual EN / 简体中文</strong> — Browser auto-detection, persistent toggle, and <strong>1,468</strong> matched V10 locale keys across UI &amp; figures.</li>
        <li>📐 <strong>Publication-Grade Export</strong> — One-click SVG, PDF, and 300–1200 DPI PNG/TIFF exports with zero text clipping.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <ul>
        <li>🎯 <strong>Focused Manual Review Queues</strong> — Step 5 dedup &amp; Step 6 screening isolate ambiguous records at the top so researchers stay fast and in control.</li>
        <li>🌍 <strong>AI Online Enrich &amp; Re-screen</strong> — Fetches missing abstracts &amp; metadata from PubMed, Europe PMC, OpenAlex &amp; Crossref before re-running AI opinions, never overwriting human decisions.</li>
        <li>🧪 <strong>Verified &amp; Reproducible</strong> — Dual-build digest checks, R cross-validation, Playwright smoke tests, <code>mypy --strict</code>, <code>bandit</code>, and <code>pip-audit</code> CI.</li>
      </ul>
    </td>
  </tr>
</table>

<a id="routes"></a>

## 🧭 Seven Analysis Routes · 七大循证分析路线

| ID | Route | 中文名称 | Core Estimators / Figures | Optional R |
| :---: | :--- | :--- | :--- | :---: |
| **A** | ⚖️ Pairwise Meta-Analysis | 两两比较 | RR / OR / MD / SMD · Forest, Funnel, LOO, Subgroups, Meta-Regression | Recommended |
| **B** | 🕸️ Network Meta-Analysis | 网状比较 | `netmeta` REML · Network Geometry, League Heatmap, P-score Ranking, Node-Split | ✅ Required |
| **C** | 🎯 Diagnostic Test Accuracy | 诊断准确性 | Bivariate binomial GLMM · Paired Forest &amp; Conditional SROC | ✅ Required |
| **D** | 📊 Prevalence / Single-Group | 患病率与单组 | GLMM / Freeman-Tukey · Proportion Forest &amp; Subgroup Cuts | Optional |
| **E** | 🔍 Etiology | 病因研究 | Adjusted Effect Sizes · Generic Inverse Variance Forest | Optional |
| **F** | 🛡️ Safety | 安全性评价 | Rare-Event OR / MH · Exact &amp; Sensitivity Analyses | Optional |
| **G** | ⏳ Prognosis | 预后研究 | HR / Survival / C-index · Log-scale Forest &amp; Follow-up Notes | Optional |

<sub>Source availability depends on credentials, subscription terms, and provider interfaces. · 数据源可用性取决于个人账号权限、订阅协议与服务接口。</sub>

<a id="quickstart"></a>

## 🚀 Quick Start · 快速开始

### 🖱️ One-Click Launch (No Command Line Needed · 免命令行一键启动)

| System | Launcher File in Project Folder |
| :--- | :--- |
| 🪟 **Windows** | Double-click **`Start-Windows.bat`** |
| 🍎 **macOS** | Double-click **`Start-macOS.command`** |
| 🐧 **Linux** | Run or double-click **`Start-Linux.sh`** |

<sub>On first run, the launcher checks for Python 3.10+, creates <code>.venv</code>, installs dependencies once (cached by SHA-256 of <code>requirements.txt</code>), and opens your browser automatically. Subsequent launches start immediately — and if the workbench is already running, it simply reopens the browser tab.</sub>

### 💻 Command Line (Optional · 命令行启动)

> Use **Python 3.12** for the documented clean-environment path.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m medaevora_evidence studio serve --host 127.0.0.1 --no-browser
```

Open 👉 **[http://127.0.0.1:8765/studio](http://127.0.0.1:8765/studio)**

1. Create a **Pairwise** project from a table (`Excel / CSV`).
2. Import [`examples/v10/A_synthetic.csv`](examples/v10/A_synthetic.csv) and save/validate rows.
3. Run the primary analysis and inspect the forest plot, prediction interval, and export bundle.

<details>
<summary><strong>🐳 Optional Docker Deployment · 可选容器化部署（日常本地使用不需要）</strong></summary>

<br />

Docker is **optional** — local Python works directly on macOS, Windows, and Linux. See [`Dockerfile`](Dockerfile) and [`docker-compose.yml`](docker-compose.yml) if you want an isolated Linux container (aligned to `mcr.microsoft.com/playwright/python:v1.66.1-noble` and `playwright==1.66.1`, verified via `candidate.yml`).

```sh
cp .env.example .env
# Edit MEDAEVORA_EVIDENCE_ACCESS_TOKEN in .env before starting
docker compose up --build
```

</details>

<details>
<summary><strong>📐 Optional R &amp; Browser Setup · 可选 R 统计环境与浏览器依赖</strong></summary>

<br />

- For browser-assisted database connectors, run `.venv/bin/python -m playwright install chromium`.
- For Route B (`netmeta`), Route C (bivariate `glmer`), and GLMM models, install **R ≥ 4.3** and use the in-app **Statistical environment** panel (`renv.lock` hashes 70/70 packages).
- Full platform notes: [Installation guide](docs/install.md) · [中文安装指南](docs/install.zh-CN.md)

</details>

<a id="architecture"></a>

## 🏗️ Architecture & Validation · 系统架构与工程验证

**FastAPI** serves the native workbench and REST API. A local **SQLite** database tracks project revisions and evidence checkpoints. Route-specific **Python and R workers** validate inputs and fit models, fed by modular search connectors and dedicated Playwright sessions.

| Check | Status | Details |
| :--- | :---: | :--- |
| 🐍 Python Matrix &amp; Security | ✅ Passing | Ubuntu 3.10 / 3.12, Windows 3.12, `ruff`, `mypy --strict`, `bandit`, `pip-audit` |
| 🌐 Bilingual &amp; Smoke Suites | ✅ Passing | 1,468 matching EN/ZH keys · 7-route R cross-check · offline 17-source search smoke |
| 📦 Reproducible Candidate Build | ✅ Verified | Double-build SHA-256 parity · clean wheel test · Linux Docker Chromium check |
| 🍎 Hosted macOS Runner | ℹ️ Non-gating | Kept visible on CI; temporarily decoupled due to GitHub-hosted arm64 queue limits |

<sub>Details: [Architecture](ARCHITECTURE.md) · [Test report](docs/test-report.md) · [Global readiness report](docs/global-validation.md) · [Changelog](CHANGELOG.md)</sub>

<a id="docs"></a>

## 📚 Documentation Hub · 文档中心

| Topic | 🇬🇧 English | 🇨🇳 简体中文 |
| :--- | :--- | :--- |
| 🔧 Installation | [install.md](docs/install.md) | [install.zh-CN.md](docs/install.zh-CN.md) |
| 📖 User Guide | [usage.md](docs/usage.md) | [usage.zh-CN.md](docs/usage.zh-CN.md) |
| 💻 Developer Guide | [development.md](docs/development.md) | [development.zh-CN.md](docs/development.zh-CN.md) |
| 🔌 REST API | [api.md](docs/api.md) | [api.zh-CN.md](docs/api.zh-CN.md) |
| 🔄 Migration | [MIGRATION.md](MIGRATION.md) | [migration.zh-CN.md](docs/migration.zh-CN.md) |
| 🏷️ Brand &amp; Naming | [medaevora-brand.md](docs/medaevora-brand.md) | [project-handbook.zh-CN.md](docs/project-handbook.zh-CN.md) |
| 🚀 Release &amp; Policy | [github-release.md](docs/github-release.md) | [license-review.md](docs/license-review.md) |

<a id="ecosystem"></a>

<details>
<summary><strong>🌐 MedAevora Ecosystem · 组织旗下项目矩阵</strong></summary>

<br />

| Product | Repository | Focus |
| :--- | :--- | :--- |
| MedAevora Omics | `medaevora-omics` | Bioinformatics analysis |
| **MedAevora Evidence** | **`medaevora-evidence`** | **Medical evidence synthesis** |
| MedAevora FollowUp | `medaevora-followup` | Intelligent oncology follow-up |
| MedAevora Agents | `medaevora-agents` | Medical agents and virtual multidisciplinary teams |
| MedAevora Skills | `medaevora-skills` | Medical AI skills |
| MedAevora Bench | `medaevora-bench` | Medical AI evaluation |
| MedAevora Research | `medaevora-research` | Medical research automation |
| MedAevora Studio | `medaevora-studio` | Integrated medical AI workspace |

See [MedAevora brand and engineering names](docs/medaevora-brand.md).

</details>

## 🤝 Contributing & Citing · 贡献与引用

- Read [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md) for testing, synthetic-fixture rules, review gates, and AI-assisted change standards.
- Report vulnerabilities privately via [SECURITY.md](SECURITY.md).
- Cite the exact tested commit revision alongside the analysis engine, route, and model using [CITATION.cff](CITATION.cff).

> [!IMPORTANT]
> **Pre-release `1.0.0rc1` · Dual-licensed `MIT OR Apache-2.0`.** MedAevora Evidence is dual-licensed under your choice of [MIT](LICENSE-MIT) or [Apache-2.0](LICENSE-APACHE) (see [LICENSE](LICENSE)). Third-party Python, R, Chromium, and database terms remain separate. [License review](docs/license-review.md) · [Changelog](CHANGELOG.md)

<div align="center">

<sub><strong>MedAevora</strong> · Open Intelligence for Medicine &amp; Science · <a href="#top">⬆️ Back to Top</a></sub>

</div>
