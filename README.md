<p align="center">
  <img src="docs/assets/logo.png" width="88" height="88" alt="Insight Orchestra">
</p>

<h1 align="center">Insight Orchestra</h1>

<p align="center"><strong>Your data, analyzed by a team of AI agents.</strong></p>

<p align="center">
  A self-hosted AI data analyst. Point it at a file or a database and a pipeline of specialist
  agents cleans the data, forms evidence-backed hypotheses, debates them, and charts what matters
  — then answers your follow-ups in plain English.<br/>
  <strong>Self-hosted. With Ollama, nothing leaves your machine.</strong>
</p>

<p align="center">
  <img alt="Self-hosted" src="https://img.shields.io/badge/self--hosted-yes-00dffd?style=flat-square&labelColor=020713">
  <img alt="Agents" src="https://img.shields.io/badge/agents-5-b085ff?style=flat-square&labelColor=020713">
  <img alt="Data sources" src="https://img.shields.io/badge/data%20sources-9-ff54f9?style=flat-square&labelColor=020713">
  <img alt="LLM providers" src="https://img.shields.io/badge/LLM%20providers-4-10d39a?style=flat-square&labelColor=020713">
  <img alt="License" src="https://img.shields.io/badge/license-Apache--2.0-98a6b8?style=flat-square&labelColor=020713">
</p>

<p align="center">
  <a href="https://marketing-insight-orchestra.vercel.app">Website</a> ·
  <a href="docs/">Docs</a> ·
  <a href="https://github.com/laban254/insight-orchestra/issues/new">Report a bug</a>
</p>

<p align="center">
  <a href="https://github.com/laban254/insight-orchestra/actions/workflows/ci.yml"><img src="https://github.com/laban254/insight-orchestra/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/laban254/insight-orchestra/actions/workflows/codeql.yml"><img src="https://github.com/laban254/insight-orchestra/actions/workflows/codeql.yml/badge.svg" alt="CodeQL"></a>
<!-- The latest *stable* release (no `include_prereleases`: the media-assets
     prerelease would otherwise win the "latest" slot). -->
  <a href="https://github.com/laban254/insight-orchestra/releases"><img src="https://img.shields.io/github/v/release/laban254/insight-orchestra" alt="Latest release"></a>
  <a href="https://github.com/laban254/insight-orchestra/stargazers"><img src="https://img.shields.io/github/stars/laban254/insight-orchestra?style=social" alt="Stars"></a>
  <a href="https://codespaces.new/laban254/insight-orchestra"><img src="https://github.com/codespaces/badge.svg" alt="Open in GitHub Codespaces"></a>
</p>

<!--
  Hosted on the "media-assets" release (github.com/laban254/insight-orchestra/releases/tag/media-assets),
  not committed: at ~8.5MB each these GIFs would dwarf every file in the repo
  and sit in history forever. That release is a pre-release with a non-version
  tag on purpose, so it never becomes the repo's "Latest" and version-parsing
  tools ignore it — a stable home for binaries that doesn't move when a real
  version ships, unlike a per-version release tag would.

  Regenerate both takes with:
    ./scripts/record_demo.py                 # light
    ./scripts/record_demo.py --theme dark    # dark
  then publish them:
    gh release upload media-assets docs/assets/demo.gif docs/assets/demo-dark.gif \
      docs/assets/demo.mp4 docs/assets/demo-dark.mp4 --clobber
-->
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://github.com/laban254/insight-orchestra/releases/download/media-assets/demo-dark.gif">
  <img alt="Insight Orchestra — a team of AI agents cleaning, hypothesising, debating and visualising a dataset" src="https://github.com/laban254/insight-orchestra/releases/download/media-assets/demo.gif">
</picture>

<p align="center"><em>A real run on the bundled Sales dataset — unedited.</em></p>

---

## What is Insight Orchestra?

Insight Orchestra is an **open-source AI data analyst you can self-host** — think Julius AI or ChatGPT's data analysis, but running on your own hardware, with your choice of LLM. The app, your files and the code sandbox always stay on your machine; what the *model* sees depends on the provider you pick (see [Data privacy](#data-privacy)). Upload a data file — CSV, TSV, Excel, JSON, or Parquet — or connect a PostgreSQL, MySQL, SQLite, or DuckDB database, and a multi-agent pipeline cleans the data, generates evidence-backed hypotheses, scores them in an LLM-refereed debate, and builds interactive Plotly charts. Then keep asking questions in plain English: an NLQ agent writes pandas code and executes it in a locked-down sandbox — or, for a connected database, writes and runs read-only SQL directly, joining across tables as needed.

It works with **your choice of LLM** — OpenAI, Anthropic, or DeepSeek in the cloud, or fully local with Ollama.

## Quick Start

**Prerequisites:** Docker & Docker Compose v2 · Git · 4 GB RAM (8 GB recommended for local LLMs)

One line, clones into `./insight-orchestra` and runs the setup wizard:

```bash
curl -fsSL https://raw.githubusercontent.com/laban254/insight-orchestra/main/install.sh | bash
```

Or clone it yourself first:

```bash
git clone https://github.com/laban254/insight-orchestra.git
cd insight-orchestra
./setup.sh
```

The script asks which LLM provider to use (Ollama by default — local, private, no API key needed), writes `backend/.env`, starts the containers, and pulls the Ollama model automatically. Run it again any time; it won't clobber an existing `backend/.env` without asking.

Images are pulled prebuilt from GitHub Container Registry, so there's no local build to sit through. To pin a specific release instead of tracking `latest`:

```bash
IO_IMAGE_TAG=v1.0.0 ./setup.sh
```

To build from source instead — for development, or on a platform we don't publish images for — use `./setup.sh --build`. See [Contributing](CONTRIBUTING.md) for the development workflow.

Fully non-interactive (works with either path above — pass the flags after `bash -s --` for the curl one-liner):

```bash
./setup.sh --provider ollama -y                        # local, no API key
./setup.sh --provider openai --api-key sk-... -y       # or anthropic / deepseek

# equivalent, without cloning first:
curl -fsSL https://raw.githubusercontent.com/laban254/insight-orchestra/main/install.sh | bash -s -- --provider ollama -y
```

Something not working? `./setup.sh doctor` checks Docker, ports, config, and running services. Prefer to configure `backend/.env` by hand instead? See the [Setup Guide](docs/SETUP.md).

### Open the app

Once `./setup.sh` finishes:

| Service | URL |
|---------|-----|
| Frontend | http://localhost:8501 |
| Backend API | http://localhost:8000 |
| Swagger Docs | http://localhost:8000/docs |

Pick one of the five bundled demo datasets, upload your own file (CSV, TSV, Excel, JSON, or Parquet), or connect a PostgreSQL/MySQL/SQLite/DuckDB database — the pipeline runs automatically either way.

## How It Works

The pipeline runs the moment you upload or select a dataset. Results — narrative, ranked insights, charts, suggested follow-ups — appear in the chat as the first message.

| Stage | Agent | Function |
|-------|-------|----------|
| 1 | **Data Janitor** | Removes duplicates; imputes missing values (median for numeric, mode for categorical); flags bias (>30% missing); detects outliers via IQR |
| 2 | **Hypothesis Bot** | Builds descriptive statistics + correlations, then asks the LLM to generate 5–8 specific, directional, evidence-backed insights referencing actual column names and numbers |
| 3 | **Debate Manager** | LLM scores each hypothesis on `confidence` and `business_value` (0–1) using the real data stats as evidence; sorts by combined score; selects consensus winner |
| 4 | **Viz Whiz** | Asks the LLM which columns best illustrate the top insight; falls back to regex extraction then structured heuristics; generates up to 6 Plotly charts |
| 5 | **Insight Summarizer** | LLM writes a 3–5 sentence narrative summarising all findings; generates 4–5 specific follow-up questions using actual column names |

Each stage streams real-time progress to the UI via SSE. See the [Agent Pipeline Guide](docs/AGENTS.md) for the full breakdown.

## Data privacy

| Provider | What leaves your machine |
|---|---|
| **Ollama** (local) | Nothing. Prompts go to the Ollama server you run. |
| **OpenAI / Anthropic / DeepSeek** | Prompts built from your data: column names and types, descriptive statistics, correlations, the most frequent values of categorical columns, the schema of a connected database, and your questions. Check `backend/app/services/` for the exact prompts. The full file is not uploaded and generated code is executed locally, but values that appear in summaries do reach the provider and are subject to its retention policy. |

Everywhere, regardless of provider: uploaded files, database connections and credentials stay on the server you run, generated code runs in a local sandbox with a scrubbed environment (no API keys). If your data cannot be summarised to a third party, use Ollama.

## Engineering highlights

- **Measured, not assumed.** A 50-question evaluation harness with hand-written ground truth and a failure taxonomy; see [Evaluation](#evaluation).
- **The sandbox is red-teamed.** 43 Python and 36 SQL escape attempts run as tests on every change; building the suite found three real escapes, all fixed. See [docs/security/sandbox.md](docs/security/sandbox.md) for the threat model, including what it does not protect against.
- **Honest scoring.** Provider errors abort a run instead of counting as wrong answers, scoring has no fuzzy percentage tolerance, and the judge that ranks hypotheses ships with a calibration kit instead of a claim ([docs/evals/judge-calibration](docs/evals/judge-calibration/)).
- **Read-only by construction.** SQLite `mode=ro` plus an authorizer, DuckDB `enable_external_access=false`, read-only Postgres/MySQL sessions; keyword filters are only the error message.

## Architecture

```mermaid
flowchart LR
    U[Browser UI] -->|upload / connect| API[FastAPI backend]
    API --> P[Pipeline: Janitor → Hypothesis Bot → Debate Manager → Viz Whiz → Summarizer]
    API --> NLQ[NLQ agents: pandas / SQL]
    P --> LLM[(LLM provider: Ollama, OpenAI, Anthropic, DeepSeek)]
    NLQ --> LLM
    NLQ -->|generated code| SB[Sandbox subprocess: AST check, RestrictedPython, limits]
    NLQ -->|generated SQL| DB[(Read-only connectors: SQLite, DuckDB, Postgres, MySQL)]
    SB --> DF[(In-memory dataset)]
    API -->|SSE progress| U
```

## Evaluation

The natural-language-to-data agent is scored on 50 questions (40 pandas, 10 SQL joins, 7 of them trick questions about fields that do not exist) against hand-written ground truth. Method and failure taxonomy: [docs/evals](docs/evals/README.md). Full report with annotated failures: [docs/evals/REPORT.md](docs/evals/REPORT.md).

| Model | Accuracy | Answerable | Trick questions | Ran OK |
|---|---|---|---|---|
| `ollama:qwen2.5:1.5b` | 56% (28/50) | 65% | 0% | 93% |
| OpenAI / Anthropic / DeepSeek | not yet run: `make eval EVAL_TARGETS=...` once keys are configured | | | |

This is a deliberately small local model, so the number shows the harness separating failure kinds (9 hallucinated columns, 6 wrong aggregations, 5 wrong filters, 1 runtime error, 1 formatting slip, and it never declined a trick question), not how a production model performs. One run, temperature 0.1: a few points of difference is noise.

The hypothesis **judge** (the Debate Manager scoring `confidence` and `business_value`) has an explicit rubric and a calibration kit: 31 hypotheses to label, and a script computing Spearman and Cohen's kappa against the judge. Agreement with human labels: **[FILL IN after labelling]**.

## Features

- **Natural Language Queries** — the NLQ agent generates pandas code, executes it in the RestrictedPython sandbox, and returns results + optional Plotly charts
- **Four LLM Providers** — OpenAI, Anthropic, DeepSeek, or Ollama (any locally-hosted model); switch provider/model at runtime, no restart needed
- **Multiple File Formats** — upload CSV, TSV, Excel (`.xlsx`), JSON, or Parquet; each is sniffed for encoding, delimiter, and date columns on the way in
- **Multi-Database Support** — PostgreSQL, MySQL, SQLite, and DuckDB, all read-only, connected through the UI (BigQuery has an experimental endpoint; see the [API Reference](docs/API_REFERENCE.md)). Includes a JOIN-capable natural-language SQL agent that answers questions directly against a connected database, across every table in scope, without materializing a table first
- **Sandboxed Code Execution** — generated code runs in a separate, resource-limited process with an import allowlist, no file I/O helpers, a scrubbed environment (no API keys) and a kill-on-timeout. It is defense in depth, not a hard security boundary (the process can still reach the network), so restrict egress if you expose it to untrusted users
- **Real-Time Agent Progress** — SSE streaming shows each agent's status, output, and duration
- **Workspace, Share & Export** — pin and compare charts, workspace history saved server-side (reopen past runs from any browser), one-click read-only share links (72 h TTL), export as an interactive HTML report, PDF, Markdown summary, or Q&A CSV
- **Optional Auth & Access Control** — off by default for local/single-user use; turn on `AUTH_ENABLED` for login, role-based access (admin/member/viewer), OIDC SSO, self-service API keys, and an audit log — see [API Reference](docs/API_REFERENCE.md#authentication)
- **5 Demo Datasets** — try it without bringing your own data

## Documentation

| Document | Purpose |
|----------|---------|
| [Setup Guide](docs/SETUP.md) | Docker and local development setup, troubleshooting |
| [Architecture](docs/ARCHITECTURE.md) | System design, component breakdown, data flow |
| [Agent Pipeline](docs/AGENTS.md) | Deep dive into all five agents + the NLQ agent |
| [Evaluation](docs/evals/README.md) | Eval method, failure taxonomy, results |
| [Sandbox threat model](docs/security/sandbox.md) | What the sandbox defends against and what it does not |
| [API Reference](docs/API_REFERENCE.md) | All REST endpoints with request/response examples |

## Roadmap

Have a request or want to influence priorities? [Open an issue](https://github.com/laban254/insight-orchestra/issues).

## Contributing

Contributions are welcome — the [Contributing Guide](CONTRIBUTING.md) covers the development workflow, code style, and how to add a new agent to the pipeline.

If Insight Orchestra is useful to you, consider **starring the repo** — it helps others find the project.

## License

Apache 2.0 — see [LICENSE](LICENSE).

**Author:** [@laban254](https://github.com/laban254)
