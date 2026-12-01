<div align="center">

# AgentBridge

**Find where AI agents belong in a legacy codebase, without touching a line of it.**

AgentBridge scans an existing Python repository, scores every function with explainable rules,
asks an LLM about only the few that matter, and writes a **Modernization Playbook**: which
components could use an agent, which framework fits (LangGraph, CrewAI or PydanticAI), and the
refactoring steps to get there.

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![Gemini](https://img.shields.io/badge/Gemini-LLM-4285F4?logo=google&logoColor=white)
![Tests](https://img.shields.io/badge/tests-49%20passing-brightgreen)

</div>

---

## Why

Most business software was written before LLM agents existed. Rewriting it is risky, and pasting a
whole codebase into an LLM is expensive, hits context limits and leaks proprietary code.
AgentBridge takes a different route:

- **Never modifies the original code.** Repositories are only read, and every run verifies the files are unchanged.
- **Explainable.** Every candidate comes with the signals, score, risk level and plain-language reason behind it.
- **Minimal code exposure.** Only candidate function bodies go to the LLM: 0.3–3.17% of the codebase in our evaluation.
- **Degrades gracefully.** If the LLM is unavailable, you still get a clearly labelled heuristics-only playbook.

## How it works

```mermaid
flowchart TD
    A[Git URL or local folder<br/>read only] --> B[1 · Ingestion<br/>file scanner, .gitignore aware]
    B --> C[2 · Static analysis<br/>AST, per-function complexity, import graph]
    C --> D[3 · Capability analysis<br/>heuristic signals → verdict + risk]
    D --> E[4 · Recommendation<br/>candidate slices → Gemini strict JSON]
    E --> F[(Modernization Playbook)]
    F -.optional.-> G[5 · Execution<br/>shadow mode, feature flag, rollback]
    E <-->|only candidate slices| H[Gemini API]
```

| Layer | What it does |
|---|---|
| **Ingestion** | Clones a repo (shallow, into a private folder) or reads a local path; honours nested `.gitignore` files |
| **Static analysis** | Parses with Python's `ast`; cyclomatic complexity *per function*; NetworkX import graph with circular and highly coupled module detection |
| **Capability analysis** | Scores each function: orchestration naming, external I/O (requests, boto3, sqlalchemy, openai, …), complexity, call fan-out. Each verdict carries a risk level and an explanation |
| **Recommendation** | Sends candidate bodies plus a names-only structure summary to Gemini under a Pydantic JSON schema, then merges the answer with the heuristic evidence |
| **Execution** *(optional)* | Runs an agent beside the original function: off, shadow or primary mode, with automatic rollback |

## Screenshots

| Analysis report | Candidates with signals |
|---|---|
| ![Report](docs/images/report.jpg) | ![Candidates](docs/images/candidates.jpg) |

| Modernization Playbook (Gemini) | Start an analysis |
|---|---|
| ![Playbook](docs/images/playbook.jpg) | ![Home](docs/images/home.jpg) |

## Results

Measured by [`agentbridge/eval/evaluate.py`](agentbridge/eval/evaluate.py) on 30 Nov 2026 (single run, arm64 laptop, threshold 20):

| Repository | Python files | Functions | Candidates | Analysis time | Code text sent to LLM |
|---|---:|---:|---:|---:|---:|
| pallets/itsdangerous | 15 | 115 | 0 | 0.05 s | 0% |
| httpie/cli | 133 | 1,066 | 7 | 0.44 s | 3.17% |
| django/django | 2,943 | 33,056 | 89 | 14.6 s | 0.30% |

Gemini (`gemini-3.5-flash`) reviewed 17 of these candidates (7 from HTTPie, 10 from Django) and judged
**none** suitable for an agent, citing security and determinism (for example credential handling, CLI
exit codes, SQL compilation). The cheap rules cast a wide net, and the LLM acts as a precision filter.
No accuracy figure is claimed, because there is no ground truth yet. Raw numbers are in
[`agentbridge/eval/results/`](agentbridge/eval/results/).

## Quick start

**Requirements:** Python 3.12+, Node 20+, Git. A Gemini API key is optional; without one, playbooks are heuristics-only.

```bash
git clone https://github.com/Vaibhavs006/AgentBridge.git
cd AgentBridge/agentbridge
cp .env.example .env          # add GEMINI_API_KEY (and GEMINI_MODEL) if you have one
```

Run the backend and frontend in two terminals, each starting from `AgentBridge/agentbridge`.

**Backend** (http://localhost:8000, API docs at `/docs`):

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn agentbridge.api.main:app --port 8000
```

**Frontend** (http://localhost:3000):

```bash
cd frontend
npm install
cp .env.example .env.local
npm run dev
```

Paste a GitHub URL (try `https://github.com/httpie/cli`), click **Analyze**, then **Generate playbook**.

> **Model note:** the default `gemini-2.5-flash` is no longer offered to new API keys. Set
> `GEMINI_MODEL=gemini-3.5-flash` (or another model your key lists) in `.env`.

### API

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/analyze` | `{"source": "<git url or absolute path>"}` → starts an analysis |
| `GET` | `/reports/{id}` | Report: complexity, dependency graph, candidates |
| `POST` | `/playbook/{report_id}` | Build the playbook (LLM + heuristics, with fallback) |
| `GET` | `/health` | Status and configuration |

### Tests and evaluation

```bash
# from AgentBridge/agentbridge
(cd backend && .venv/bin/python -m pytest)      # 49 tests, no network needed
backend/.venv/bin/python eval/evaluate.py       # clones 3 repos and records metrics
```

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `GEMINI_API_KEY` | none | Gemini key; leave empty for heuristics-only playbooks |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Model used for recommendations |
| `COMPLEXITY_THRESHOLD` | `20` | Cyclomatic complexity counted as "high" |

More options are listed in [`agentbridge/.env.example`](agentbridge/.env.example). Keys are never hard-coded.

## Project structure

```
agentbridge/
├── backend/agentbridge/
│   ├── ingestion/        # file scanner, git/local source
│   ├── analysis/         # AST parser, complexity, dependency graph
│   ├── capability/       # heuristic detector
│   ├── recommendation/   # slice collector, Gemini client, recommender
│   ├── execution/        # shadow-mode wrapper
│   └── api/              # FastAPI app
├── backend/tests/        # pytest suite + fixtures
├── frontend/             # Next.js 16 UI
└── eval/                 # evaluation script and results
```

Detailed technical notes are in [`agentbridge/README.md`](agentbridge/README.md).

## Roadmap

AgentBridge is actively developed. Planned next steps:

- [ ] Manual expert validation of candidates (precision/recall)
- [ ] Evaluation on business-style applications with workflow logic
- [ ] Multi-language support (Java, JavaScript) via tree-sitter
- [ ] Wider I/O detection (aiohttp, psycopg2, pymongo, …) and data-flow signals
- [ ] Generate starter LangGraph / CrewAI / PydanticAI code per recommendation
- [ ] Persistent feature flags, job queue and authentication

Ideas and issues are welcome.

## Known limits

Python only; static analysis cannot see dynamic imports; the rule-based framework hint is coarse;
`/analyze` can read any local folder the server can access, so run it locally only.

## Authors

**Vaibhav S** and **Vishruth Kannalli**, Department of Information Science and Engineering, RV College of Engineering, Bengaluru.
Guided by **Dr. Merin Meleet**.
