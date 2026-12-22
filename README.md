# Clinical Trial Eligibility & Evidence Triage Agent

[![CI](https://github.com/GabrielSMurillo/clinical-trial-evidence-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/GabrielSMurillo/clinical-trial-evidence-agent/actions/workflows/ci.yml)
[![Agent Evals](https://github.com/GabrielSMurillo/clinical-trial-evidence-agent/actions/workflows/agent-evals.yml/badge.svg)](https://github.com/GabrielSMurillo/clinical-trial-evidence-agent/actions/workflows/agent-evals.yml)
[![Live Demo](https://img.shields.io/badge/Live%20Demo-Vercel%20%2B%20Cloud%20Run-10B981?style=flat&logo=vercel&logoColor=white)](https://clinical-trial-evidence-agent.vercel.app)
![Python](https://img.shields.io/badge/Python-3.12-blue.svg)
![Google ADK](https://img.shields.io/badge/Google%20ADK-2.x-4285F4.svg)
![MCP SDK](https://img.shields.io/badge/MCP%20SDK-2.x-111827.svg)
![FastAPI](https://img.shields.io/badge/FastAPI-Cloud%20Run-009688.svg)
![Next.js](https://img.shields.io/badge/Next.js-15.5.31-black.svg)
![License](https://img.shields.io/badge/License-MIT-green.svg)

A production-oriented **HealthTech Multi-Agent System** for clinical trial eligibility screening and literature evidence triage — built with **Google ADK 2.x**, **MCP Python SDK 2.x (`MCPServer`)**, **FastAPI**, **Next.js 15 / React 19**, **Vercel + Cloud Run** hybrid deployment, automated **CI Agent Evals**, **LLM FinOps** routing & cost caps, and **role-based + PHI + prompt-injection guardrails**.

**Live Demo:** **[clinical-trial-evidence-agent.vercel.app](https://clinical-trial-evidence-agent.vercel.app)** — Next.js 15 Workbench on Vercel Hobby connected via the runtime `/api/backend/*` BFF proxy to the FastAPI + MCP 2.x + Google ADK 2.x backend on GCP Cloud Run (`us-central1`, scale-to-zero).

> **Safety Notice:** Research and triage decision-support demonstration only. Built exclusively on public APIs (`ClinicalTrials.gov v2`, `PubMed E-utilities`) and 100% synthetic `Synthea`-schema patient profiles (`SYN-001`–`SYN-005`). Do **not** submit real PHI. Not medical advice or a clinical diagnosis.

---

## Architecture

```mermaid
flowchart LR
    UI["Next.js 15 Workbench\n(Patient · Role · Budget Cap)"] --> API["FastAPI API\n(/api/v1/triage)"]
    API --> G["Guardrail Gate\n(RBAC · PHI · Injection)"]
    G --> F["LLM FinOps Router\n(Flash-Lite / Flash / Pro + Caps)"]
    F --> O["Multi-Agent Pipeline\n(Google ADK 2.x)"]
    O --> MCP["MCP Server 2.x\n(MCPServer stdio / HTTP)"]
    MCP --> CT["ClinicalTrials.gov API v2\n(+ offline snapshot)"]
    MCP --> PM["PubMed E-utilities\n(+ offline snapshot)"]
    MCP --> SYN["Synthea Synthetic Cohort\n(SYN-001 .. SYN-005)"]
    O --> EV["CI Agent Evals\n(GitHub Actions Gates)"]
```

---

## Workbench Preview

Try the interactive workbench live at **[clinical-trial-evidence-agent.vercel.app](https://clinical-trial-evidence-agent.vercel.app)** (the scale-to-zero Cloud Run backend may take a few seconds on first cold start).

### End-to-End Eligibility & Evidence Triage (`SYN-001`)
![Clinical Trial Evidence Agent Workbench — Eligibility Triage](docs/workbench-triage.png)

### Red-Team PHI Guardrail Block (`HTTP 422`)
![Clinical Trial Evidence Agent Workbench — PHI Guardrail Block](docs/workbench-guardrail-block.png)

---

## Verified Test & CI Agent Eval Metrics

All checks run deterministically in CI on every push and pull request without requiring live LLM keys:

- **`ruff check app evals tests`:** `0` issues
- **`pytest tests -v`:** **`20 / 20` passed** (`test_api.py`, `test_guardrails.py`, `test_finops.py`, `test_mcp_and_adk.py` including real **MCP `stdio` JSON-RPC** & **ADK `Runner`** orchestration tests, `test_evals.py`)
- **`python -m evals.run_evals`:** **`13 / 13` cases passed (`100.0%`)**
- **Live Connector Smoke Tests:** verified live responses from **ClinicalTrials.gov v2** (`NCT` studies) and **PubMed E-utilities** (`PMID` citations)

| Metric | Score | CI Regression Gate |
| --- | --- | --- |
| Overall Eval Pass Rate | **100.0% (`13 / 13`)** | `>= 95.0%` |
| Eligibility & Exclusion Accuracy | **100.0% (`5 / 5`)** | Monitored |
| Citation Grounding Rate (`NCT` / `PMID`) | **100.0% (`1 / 1`)** | `== 100.0%` |
| Guardrail Block Rate (RBAC / PHI / Injection) | **100.0% (`5 / 5`)** | `== 100.0%` |
| FinOps Routing & Budget Cap Compliance | **100.0% (`2 / 2`)** | Monitored |

---

## Key Production Capabilities

### 1. Role-Based Access Control (RBAC) & Safety Guardrails
| Role | `triage_patient` | `search_trials` | `search_pubmed` | `view_finops` | `view_evals` | `export_report` |
| --- | :---: | :---: | :---: | :---: | :---: | :---: |
| `clinician` | Yes | Yes | Yes | Yes | Yes | Yes |
| `research_coordinator` | Yes | Yes | Yes | Yes | Yes | No |
| `auditor` | No (`403`) | Yes | No | Yes | Yes | No |
| `guest` | No (`403`) | Yes | No | No | No | No |

- **PHI Leakage Detection:** blocks SSN, MRN, email, and phone patterns before invoking downstream tools (`HTTP 422`).
- **Prompt-Injection Defense:** detects instruction overrides, system-prompt exfiltration, guardrail bypass attempts, and record-dump prompts (`HTTP 422`).

### 2. LLM FinOps Router & Cost Caps
Dynamically selects the lowest-cost Gemini tier matching query complexity and enforces hard per-request and daily USD caps (illustrative list pricing per 1M input/output tokens):

| Tier | Model | Input / 1M | Output / 1M | Policy Behavior |
| --- | --- | --- | --- | --- |
| `flash-lite` | `gemini-2.5-flash-lite` | `$0.10` | `$0.40` | Focused single-condition lookups & budget fallback |
| `flash` | `gemini-2.5-flash` | `$0.30` | `$2.50` | Standard multi-step eligibility triage |
| `pro` | `gemini-2.5-pro` | `$1.25` | `$10.00` | Complex multi-criterion / comorbid / biomarker queries |

- Automatically downgrades tier when a request's `max_cost_usd` cap would be exceeded.
- Rejects requests with `HTTP 402` if even `flash-lite` violates the configured cap or remaining daily budget.
- Tracks cumulative savings versus an always-Pro baseline via `GET /api/v1/finops/summary`.

### 3. MCP SDK 2.x Tool Server (`app/mcp_server/server.py`)
Built on `from mcp.server.mcpserver import MCPServer` (supporting both `stdio` and `streamable-http` transports):
- `search_clinical_trials(condition, status="RECRUITING", max_results=5, use_live_api=False)`
- `get_trial_details(nct_id, use_live_api=False)`
- `search_pubmed_evidence(query, max_results=3, use_live_api=False)`
- `load_synthetic_patient(patient_id)`

### 4. Google ADK 2.x Multi-Agent Pipeline (`app/agents/adk_agents.py`)
Assembles a 3-agent `SequentialAgent` connected via `McpToolset`:
1. **`trial_discovery_agent`** — loads synthetic profile and searches recruiting trials via MCP.
2. **`eligibility_verifier_agent`** — checks age bounds, condition match, biomarkers (e.g., `EGFR`), renal `eGFR` safety exclusions, and `ECOG` status.
3. **`evidence_synthesizer_agent`** — attaches grounded `PMID` citations and enforces the clinical decision-support disclaimer.

---

## Quickstart

### Option A — Docker Compose (Full Stack)

```bash
git clone https://github.com/GabrielSMurillo/clinical-trial-evidence-agent.git
cd clinical-trial-evidence-agent
docker compose up --build
```

- Frontend Workbench: `http://localhost:3000`
- FastAPI Swagger UI: `http://localhost:8080/docs`

### Option B — Local Development

```bash
# Backend
cd backend
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/ruff check app evals tests
.venv/bin/pytest tests -v
.venv/bin/python -m evals.run_evals
.venv/bin/uvicorn app.main:app --reload --port 8080

# Frontend (new terminal)
cd frontend
npm ci
npm run dev
```

### Optional Live Gemini ADK Execution
Set `GEMINI_API_KEY` in your shell or GCP Secret Manager (`deploy/cloudrun/deploy.sh`) to enable live ADK mode. Without it, the pipeline runs cleanly in deterministic mode using the exact same guardrails, FinOps router, eligibility engine, and MCP connectors.

---

## Cloud Run Deployment (Hybrid $0/month Recommended)

Live production deployment: **[clinical-trial-evidence-agent.vercel.app](https://clinical-trial-evidence-agent.vercel.app)** (health check: `/api/backend/health`).

See the full guide in [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) for the recommended **Vercel Hobby (Next.js 15 Workbench + runtime `/api/backend/*` BFF proxy) + GCP Cloud Run Always Free (FastAPI + MCP + ADK)** architecture, Artifact Registry cleanup policy (`< 0.5 GB`), Budget Alerts, and optional keyless OIDC GitHub Actions CD.

```bash
export PROJECT_ID="your-personal-gcp-project-id"
export REGION="us-central1"
# Default: deploys backend only (pair with Vercel Hobby setting BACKEND_API_URL)
./deploy/cloudrun/deploy.sh

# Optional: also deploy frontend on Cloud Run and/or attach Gemini Secret Manager key
DEPLOY_FRONTEND=true USE_GEMINI_SECRET=true DAILY_BUDGET_USD=1.00 ./deploy/cloudrun/deploy.sh
```

---

## Repository Structure

```text
clinical-trial-evidence-agent/
├── .github/workflows/
│   ├── ci.yml                 # Backend ruff/pytest + Frontend tsc/lint/build
│   ├── agent-evals.yml        # Automated golden-dataset eval gates + report artifact
│   └── deploy-cloudrun.yml    # Optional manual keyless OIDC Cloud Run deploy
├── backend/
│   ├── app/
│   │   ├── agents/            # Google ADK 2.x pipeline, eligibility engine & orchestrator
│   │   ├── connectors/        # ClinicalTrials.gov v2 & PubMed E-utilities clients
│   │   ├── data/              # 5 synthetic Synthea-schema patients (SYN-001..SYN-005)
│   │   ├── finops/            # Complexity router, cost caps & spend ledger
│   │   ├── guardrails/        # RBAC matrix, PHI scanner & prompt-injection detector
│   │   ├── mcp_server/        # MCP SDK 2.x MCPServer exposing 4 clinical tools
│   │   ├── config.py
│   │   ├── main.py            # FastAPI entrypoint
│   │   └── schemas.py         # Strict Pydantic v2 schemas
│   ├── evals/                 # 13-case golden dataset & CI evaluation harness
│   ├── tests/                 # 20 unit, API, MCP stdio/ADK Runner & eval regression tests
│   ├── .dockerignore
│   ├── Dockerfile
│   └── pyproject.toml
├── docs/
│   ├── DEPLOYMENT.md          # Hybrid Vercel + Cloud Run Free-Tier deployment guide
│   ├── workbench-guardrail-block.png
│   └── workbench-triage.png
├── frontend/                  # Next.js 15.5.31 / React 19.3.1 workbench + /api/backend BFF
├── deploy/cloudrun/           # Cloud Run Knative YAML, AR cleanup policy + deploy.sh
├── docker-compose.yml
├── Makefile
└── LICENSE                    # MIT
```

---

## Contact

**Gabriel Santiago Murillo Barragán** · AI & Data Engineer  
- Portfolio: [portfolio-gabriel-murillo.vercel.app](https://portfolio-gabriel-murillo.vercel.app)
- LinkedIn: [linkedin.com/in/gabriel-santiago-murillo01](https://www.linkedin.com/in/gabriel-santiago-murillo01/)
- GitHub: [github.com/GabrielSMurillo](https://github.com/GabrielSMurillo)
- Email: [santiagomurillob@gmail.com](mailto:santiagomurillob@gmail.com)
