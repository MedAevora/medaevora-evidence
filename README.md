# MedAevora Evidence

MedAevora's local workbench for medical evidence synthesis. Founder: Bin Li, MD, PhD.

[MedAevora project names](docs/medaevora-brand.md) · [简体中文](README.zh-CN.md) · [Installation](docs/install.md) · [User guide](docs/usage.md) · [Developer guide](docs/development.md) · [API](docs/api.md)

MedAevora Evidence helps researchers connect literature search and screening decisions to extracted study data, analysis revisions, and figures. It supports work on an existing evidence collection as well as analysis of an already curated dataset.

| Start with | Workbench flow |
|---|---|
| Research question | Choose an analysis route, register a protocol, search available sources, and review evidence |
| References or PDFs | Stage imports, deduplicate, screen, review full texts, and extract fields |
| Excel or CSV | Import structured data, validate the analytical unit, calculate, and export |

The seven routes cover pairwise and network meta-analysis, diagnostic test accuracy, prevalence or single-group analysis, etiology, safety, and prognosis. Source availability depends on credentials, subscription terms, and provider interfaces. The workbench supports review checkpoints and traceable evidence. A configured model can assist with eligible material. Model suggestions require evaluation by the researcher.

## Quick start

Use Python 3.12 for the documented clean-environment path.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m medaevora_evidence studio serve --host 127.0.0.1 --no-browser
```

Open [the local workbench](http://127.0.0.1:8765/studio). For a repeatable demonstration, create a pairwise project from a table, import the synthetic pairwise CSV, save and validate it, run the primary analysis, and review the result for export. Some models require the optional R environment. [synthetic pairwise example](examples/v10/A_synthetic.csv) · [R and browser setup](docs/install.md)

![V10 workbench showing the local synthetic pairwise example and a generated forest plot](docs/studio-demo.png)

## Architecture and validation

FastAPI serves the native workbench and API. A local SQLite store records project revisions and evidence. Route-specific Python and R workers validate inputs and fit models. Search connectors, local file imports, and the dedicated browser feed the existing evidence workflow. [Architecture](ARCHITECTURE.md)

The local release candidate includes test and packaging instructions, source safety checks, and bilingual V10 interface coverage for the areas listed in the readiness report. V9 and V10 share language preferences for navigation and enrolled controls. Some dynamic statuses, historical screens and model workflow messages can still appear in Chinese. [Global readiness report](docs/global-validation.md)

## Contributing and citing

Read the contribution and engineering guidance for testing, fixtures, review, and model-assisted changes. Cite the exact tested source revision and record the analysis engine, route, and model in reproducibility reports. [Contributing](CONTRIBUTING.md) · [Citation metadata](CITATION.cff)

**Owner-review candidate.** The current non-commercial terms are specified in LICENSE. Public distribution and the choice of an open-source license require the project owner's approval. [Current terms](LICENSE) · [License assessment](docs/license-review.md)
