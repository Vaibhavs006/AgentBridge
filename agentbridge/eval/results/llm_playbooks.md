LLM playbook run: 2026-11-30, model gemini-3.5-flash (gemini-2.5-flash returned 404 'no longer available to new users'; gemini-3.8-flash returned 503 'high demand').
Reports are from the eval run of the same day (eval/results/results.md).

| Repo | Report | Model | Heuristic candidates | Slices sent | Reviewed by LLM | LLM: agent suitable | Prompt chars | Latency (s) | Attempts |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| httpie/cli | 1571b6a1a0e8 | gemini-3.5-flash | 7 | 7 | 7 | 0 | 34177 | 48.36 | 3 |
| django/django | 831d3913a1e9 | gemini-3.5-flash | 89 | 11 | 10 | 0 | 76905 | 33.58 | 1 |

Second httpie run (same day, after fixing how "not recommended" entries are shown): gemini-3.5-flash, 1 attempt, 30.05 s, 7 reviewed, 0 judged suitable. This is the playbook stored in data/playbooks/1571b6a1a0e8.json.
Django: three later retries all returned 503 "high demand"; the last fallback overwrote data/playbooks/831d3913a1e9.json with a heuristics-only playbook. The Gemini figures for Django in the table above come from the first, successful run (log output of that run).
