<div align="center">

# AgentBridge

**Find where AI agents belong in a legacy codebase, without touching a line of it.**

AgentBridge scans an existing repository in any of 14 languages, scores every function with explainable rules,
asks an LLM about only the few that matter, and writes a **Modernization Playbook**: which
components could use an agent, which framework fits (LangGraph, CrewAI or PydanticAI), and the
refactoring steps to get there.

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![Gemini](https://img.shields.io/badge/Gemini-LLM-4285F4?logo=google&logoColor=white)
![Tests](https://img.shields.io/badge/tests-103%20passing-brightgreen)

![AgentBridge in 24 seconds: 1,436 functions read, 3 good fits found](docs/images/demo.gif)

[Download the video with sound](https://github.com/Vaibhavs006/AgentBridge/raw/main/docs/agentbridge-demo.mp4) (24 seconds, 7 MB)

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
| **Static analysis** | Parses Python with `ast`, and JavaScript, TypeScript, Java, Go, Ruby, PHP, C#, C, C++, Rust, Kotlin, Scala and Swift with tree-sitter; cyclomatic complexity *per function*; NetworkX import graph with circular and highly coupled module detection |
| **Capability analysis** | Scores each function: making sense of human text (parsing emails, extracting invoices), orchestration naming, external I/O (HTTP, databases, queues, cloud, payments and LLM libraries), complexity, call fan-out. Each verdict carries a risk level and an explanation |
| **Recommendation** | Sends candidate bodies plus a names-only structure summary to Gemini under a Pydantic JSON schema, then merges the answer with the heuristic evidence. All candidates are reviewed in batches, reruns ask only about functions not reviewed yet, and a failed call never erases an earlier review. Recommended functions get starter code for LangGraph, CrewAI or PydanticAI |
| **Execution** *(optional)* | Runs an agent beside the original function: off, shadow or primary mode, with automatic rollback |

## Screenshots

| Start with a GitHub link | See what was found |
|---|---|
| ![Home](docs/images/home.jpg) | ![Findings](docs/images/report.jpg) |

| Get an action plan | Judge the results yourself |
|---|---|
| ![Action plan](docs/images/playbook.jpg) | ![Labelling](docs/images/label.jpg) |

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

### Business applications and the ML experiment

Agents fit better where code handles messy text. Gemini judged 11 of 125 reviewed candidates suitable in
mealie, django-helpdesk and paperless-ngx (support e-mails, scraped recipes, scanned documents). Details:
[`business_apps.md`](agentbridge/eval/results/business_apps.md).

We also trained a classifier (logistic regression and random forest) on static features, using Gemini's
verdicts on 118 randomly sampled functions as labels. **It did not work:** with only 10 positive examples its best
F1 was 0.05, far too weak to use, so no model is shipped. The rules also agreed poorly with Gemini on this sample: 7 of
the 10 functions it liked were not rule candidates. A new signal for code that interprets human text cut that to 5
([`rules_before_after.md`](agentbridge/eval/results/rules_before_after.md)), but it was designed on this same sample, so it
still needs a fresh test. These numbers measure agreement with an LLM, not accuracy.
Details: [`classifier_llm.md`](agentbridge/eval/results/classifier_llm.md).

To improve this, label functions by hand on the `/label` page, then run:

```bash
backend/.venv/bin/pip install -r backend/requirements-ml.txt
backend/.venv/bin/python eval/train_classifier.py
```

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

### API

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/analyze` | `{"source": "<git url or absolute path>"}` → starts an analysis |
| `GET` | `/reports/{id}` | Report: complexity, dependency graph, candidates |
| `POST` | `/playbook/{report_id}` | Build the playbook (LLM + heuristics, with fallback) |
| `GET` | `/scaffold/{report_id}?function_id=…` | Starter agent code for a recommended function |
| `GET`, `POST` | `/labelling` | Next function to label; save a label |
| `GET` | `/health` | Status and configuration |

### Tests and evaluation

```bash
# from AgentBridge/agentbridge
(cd backend && .venv/bin/python -m pytest)      # 103 tests, no network needed
backend/.venv/bin/python eval/evaluate.py       # clones 3 repos and records metrics
```

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `GEMINI_API_KEY` | none | Gemini key; leave empty for heuristics-only playbooks |
| `GEMINI_MODEL` | `gemini-3.5-flash` | Model used for recommendations |
| `GEMINI_FALLBACK_MODEL` | `gemini-flash-lite-latest` | Smaller model used when the main one has no daily quota left; its answers are marked as unconfirmed |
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
│   ├── ml/               # classifier features, model and labels
│   ├── execution/        # shadow-mode wrapper
│   └── api/              # FastAPI app
├── backend/tests/        # pytest suite + fixtures
├── frontend/             # Next.js 16 UI
└── eval/                 # evaluation script and results
```

Detailed technical notes are in [`agentbridge/README.md`](agentbridge/README.md).

## Roadmap

AgentBridge is actively developed. Planned next steps:

- [x] Evaluation on business-style applications with workflow logic
- [x] 14 languages via tree-sitter
- [x] Wider I/O detection
- [x] Starter LangGraph / CrewAI / PydanticAI code per recommendation
- [ ] Human labels for real precision and recall (the labelling page and scripts are ready)
- [ ] Data-flow signals
- [ ] Persistent feature flags, job queue and authentication

Ideas and issues are welcome.

## Known limits

The file-connection map covers Python, JavaScript, TypeScript, Java, Kotlin and Scala only. Static analysis cannot see dynamic imports, and TypeScript path aliases such as `@/x` are not followed in the dependency graph; the rule-based framework hint is coarse;
`/analyze` can read any local folder the server can access, so run it locally only.

## Authors

**Vaibhav S** and **Vishruth Kannalli**, Department of Information Science and Engineering, RV College of Engineering, Bengaluru.
Guided by **Dr. Merin Meleet**.
