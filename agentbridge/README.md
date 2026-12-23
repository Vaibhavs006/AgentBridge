# AgentBridge

> These notes describe the first version (Python only, November 2026). For languages, batching, starter code
> and the ML classifier added since, see the [main README](../README.md).

AgentBridge analyses an existing (legacy) Python codebase and recommends where agentic, LLM-based
components could be added **without rewriting or modifying the original system**. Give it a Git URL or a
local folder and it produces:

1. an **analysis report**: per-function cyclomatic complexity, an internal import graph with circular and
   highly coupled modules, and a list of agent candidates with the signals behind each verdict;
2. a **Modernization Playbook**: for each candidate, a framework (LangGraph, CrewAI or PydanticAI), an
   integration pattern, and concrete refactoring steps that only *add* code next to the original.

The original code is only read. Git URLs are shallow-cloned into a private folder under `data/workspace/`
that is deleted after analysis. Local folders are never written to. Every report records whether file sizes
and mtimes were identical before and after analysis (`source_unchanged`).

## Architecture

```
backend/agentbridge/
  ingestion/       1. FileScanner (nested .gitignore support), repo_source (git clone / local path)
  analysis/        2. ASTParser, ComplexityCalculator (per function), DependencyGraph (networkx)
  capability/      3. HeuristicDetector (signals → verdict, risk, explanation, framework hint)
  recommendation/  4. SliceCollector, LLMClient (Gemini, strict JSON), Recommender (merge + fallback)
  execution/       5. AgentBridge shadow wrapper: feature flag, shadow mode, rollback switch
  pipeline.py         runs layers 1-4 and persists JSON
  storage.py          JSON files under data/ (reports/, slices/, playbooks/)
  api/main.py         FastAPI app
frontend/          Next.js 16 (App Router) + TypeScript + Tailwind
eval/evaluate.py   evaluation script (3 sample repos)
```

**How a candidate is chosen (layer 3).** Each function gets weighted signals:

| Signal | Weight | Rule |
|---|---:|---|
| `orchestration_name` | 2 | name token starts with process, manage(r), workflow, run, execut(e), generat(e), analyz/analys(e), service, task |
| `orchestration_class` | 1 | otherwise, its class name matches the same keywords |
| `external_io_direct` | 3 | body uses a name imported from requests, httpx, boto3, sqlalchemy, redis, openai, anthropic, google (aliases and function-level imports resolved; ignored if the repo *is* that package) |
| `external_io_module` | 1 | otherwise, its module imports one of those libraries |
| `high_complexity` | 3 | cyclomatic complexity ≥ `COMPLEXITY_THRESHOLD` (default 20) |
| `moderate_complexity` | 1 | otherwise, complexity ≥ threshold / 2 |
| `high_call_fanout` | 1 | ≥ 8 distinct non-builtin call targets |

A function is a **candidate** if its score is ≥ 4 and it is not hard-rejected. Hard rejections are test code,
dunder methods, and trivial functions (≤ 3 lines with no I/O). Risk (low, medium, high) comes from
complexity, module coupling (fan-in or the "highly coupled" flag), membership in an import cycle, and
side-effecting I/O (database, cloud, cache). Every verdict comes with a plain-language explanation.

**What goes to the LLM (layer 4).** Only the source lines of candidate functions (decorators, signature and
body), each capped at `MAX_SLICE_CHARS`, plus a names-only structure summary. Slices are taken in score
order until `MAX_PROMPT_SLICE_CHARS` is used up; the rest are listed as `omitted_candidates`. Gemini is
called with `response_mime_type="application/json"` and a Pydantic response schema, and the response is
validated again on our side. The LLM output is then merged with the heuristic evidence:

- `function_id`s the LLM invents are dropped.
- Confidence is clamped to 0–1.
- Disagreement with the heuristic framework is flagged.

If the key is missing, or the call or validation fails (after one retry), the playbook is built from
heuristics only. It is then marked `mode: "heuristics-only"` with a `fallback_reason`, and the error is
logged with context.

## Setup

Requirements: Python 3.12+ and Node 20+ (developed with Python 3.14.2 and Node 24; 3.12 itself was not
installed on the build machine, so the code is written to 3.12 syntax but was not run on it), plus `git`
on PATH.

```bash
cd agentbridge
cp .env.example .env            # then set GEMINI_API_KEY (optional; without it playbooks are heuristics-only)
```

Backend:

```bash
cd agentbridge/backend
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Frontend:

```bash
cd agentbridge/frontend
npm install
cp .env.example .env.local      # NEXT_PUBLIC_API_URL=http://localhost:8000
```

## Run

Terminal 1, the API on http://localhost:8000 (docs at `/docs`):

```bash
cd agentbridge/backend
.venv/bin/uvicorn agentbridge.api.main:app --port 8000
```

Terminal 2, the UI on http://localhost:3000:

```bash
cd agentbridge/frontend
npm run dev
```

In the UI, paste a Git URL (or an absolute folder path), press **Analyze**, wait for the report, then press
**Generate playbook**.

### API

| Method | Path | Body / notes |
|---|---|---|
| GET | `/health` | status, whether an LLM key is configured, model, threshold |
| POST | `/analyze` | `{"source": "<git url or absolute path>"}` (also accepts `repo_url` / `path`; `"wait": true` runs synchronously). Returns `202 {"id", "status": "running"}` |
| GET | `/reports/{id}` | full report; `status` is `running`, `completed` or `failed` |
| GET | `/reports` | recent reports |
| POST | `/playbook/{report_id}` | builds (or rebuilds) and stores the playbook |
| GET | `/playbook/{report_id}` | stored playbook |

```bash
curl -s -X POST localhost:8000/analyze -H 'content-type: application/json' -d '{"source":"https://github.com/httpie/cli","wait":true}'
```

### Tests

```bash
cd agentbridge/backend
.venv/bin/python -m pytest
```

There are 49 tests. They cover FileScanner, ASTParser, ComplexityCalculator (hand-counted fixtures),
DependencyGraph, HeuristicDetector, SliceCollector, the Recommender with a fake Gemini backend (merge, bad
JSON, exceptions, hallucinated ids), the execution wrapper, and the API end to end. Fixtures are in
`backend/tests/fixtures/`. No test calls the real Gemini API.

### Execution layer (optional)

```python
from agentbridge.execution.shadow import AgentBridge, Mode

bridge = AgentBridge()
process_order = bridge.wrap("agentbridge.ordermanager.process_order", original=process_order, agent=my_agent)
bridge.flags.set("agentbridge.ordermanager.process_order", Mode.SHADOW)   # or env AGENTBRIDGE_FLAG_..._=shadow
bridge.rollback("agentbridge.ordermanager.process_order")                 # kill switch
```

The modes are:

- **off** (the default): only the original runs.
- **shadow**: the original's result is returned; the agent also runs and disagreements are logged.
- **primary**: the agent's result is returned. If the agent fails, the original runs instead, and after 3
  consecutive failures the flag rolls back to off automatically.

## Evaluation

```bash
cd agentbridge
backend/.venv/bin/python eval/evaluate.py      # writes eval/results/results.{json,md}
```

The script analyses three public repositories (small, medium, large), builds each playbook, and records:

- file and function counts;
- processing time, split into fetch (git clone) and analysis;
- the share of codebase text sent to the LLM. "Code text sent" is verbatim function slices divided by all
  scanned Python source. "Incl. structure summary" adds the names-only summary.

When no API key is set, the LLM is not called. In that case the prompt is still built, and its size is
reported as what *would* be sent.

**Results (copied verbatim from `eval/results/results.md`, a single run):**

Run: 2026-11-05 08:56 UTC · Python 3.14.2 · Darwin arm64 · COMPLEXITY_THRESHOLD=20 · LLM configured: False · 1-min load avg at start: 22.7 (single run; wall-clock times are noisy)

| Repo | Commit | Python files | Functions | LOC | Candidates | Analysis time (s) | Fetch (s) | Code text sent to LLM | incl. structure summary | Playbook mode |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| small: pallets/itsdangerous | `672971d66a` | 15 | 115 | 1,359 | 0 | 0.101 | 2.859 | 0.0% (0 / 59,558 chars) | 4.42% | heuristics-only |
| medium: httpie/cli | `5b604c37c6` | 133 | 1,066 | 15,532 | 7 | 0.584 | 5.072 | 3.17% (18,633 / 587,753 chars) | 5.19% | heuristics-only |
| large: django/django | `ca3f31b255` | 2,943 | 33,001 | 460,708 | 88 | 25.9 | 12.443 | 0.3% (59,394 / 19,580,233 chars) | 0.36% | heuristics-only |

How to read these numbers:

- The machine was heavily loaded during the run (load average about 15–23). Django's analysis time ranged
  from about 16 s to 42 s across four runs that day, so treat timings as rough.
- For itsdangerous, the 4.42% "incl. summary" is hypothetical: with zero candidates, no prompt is built.
- On Django, 77 of the 88 candidates did not fit in the default 60,000-char slice budget and were not
  included in the prompt.
- **No accuracy figures are reported.** There is no ground truth for which functions *should* get an agent.
  This evaluation measures coverage and cost, not correctness.

### Manual validation

No manual validation has been performed yet. When someone reviews candidates by hand, record it here and
label it as manual validation:

| Date | Reviewer | Repo @ commit | Candidates reviewed | Judged useful | Notes |
|---|---|---|---:|---:|---|
| — | — | — | — | — | not yet performed |

## Status

**Works (implemented, tested, and run against real repositories):**

- Ingestion from Git URLs (shallow clone into a private folder) or absolute local paths. Handles nested
  `.gitignore` files with negation, a default list of excluded directories, and symlink and size guards.
- AST extraction of functions, methods, nested functions, defs inside `if`/`try`, async functions,
  decorators, signatures, calls, and imports (relative imports resolved). Python 2 and other unparseable
  files are recorded, not fatal.
- Per-function cyclomatic complexity, using documented counting rules.
- The internal import graph: cycles (strongly connected components plus a bounded list of simple cycles),
  fan-in, fan-out, instability, and a highly coupled flag (mean + 2σ of degree, with a floor of 8).
- The heuristic detector, with verdicts, risk levels, explanations, and a framework hint.
- Slice extraction with exact character accounting and budgets.
- The Gemini client: strict JSON schema, validation, one retry, timeout. The heuristics-only fallback is
  clearly marked.
- FastAPI endpoints, JSON storage with atomic writes and path-safe ids, and the Next.js UI (start an
  analysis, view the report and dependency graph, view the playbook).
- The evaluation script.

**Stubbed or partial:**

- **The real Gemini path is not exercised in this build.** No API key was available, so the playbook for
  every evaluated repo is heuristics-only. The client is tested against a fake backend, but the real Gemini
  call itself has not been run.
- **Execution layer:** the wrapper (flags, shadow mode, fallback, auto and manual rollback, sync and async)
  is implemented and unit-tested. AgentBridge does **not** generate the agents themselves; you supply the
  agent callable. Shadow-mode agent calls run inline, which adds latency. Flags are in memory per process
  (or set through env vars), not persisted.

## Known limits

- **Only Python files are analysed.** Other languages are counted by the scanner but not parsed.
- The I/O signal only detects the eight libraries in the spec (configurable in code). Code using `urllib`,
  `aiohttp`, `psycopg2`, `pymongo` and similar is not flagged as I/O. Name matching is token-based, so
  `run` also matches `runner` (but not `runtime`).
- The heuristic framework choice is coarse. Complexity ≥ threshold/2 always maps to LangGraph, so on
  Django all 88 candidates got LangGraph. Treat it as a starting hint for the LLM or a human.
- Dependency resolution is static. It does not see `importlib` or other dynamic imports. Two modules with
  the same dotted name in different roots map to the first one found.
- Large repos: reports keep the 5,000 most complex functions and 1,000 rejected entries (totals are always
  in `stats`). The graph view shows at most 120 connected modules.
- `POST /analyze` accepts any absolute local path the server process can read. Run it locally only, and do
  not expose it to untrusted networks.
- Background analyses run in-process (FastAPI `BackgroundTasks`), so a server restart loses runs that are
  still in progress.
