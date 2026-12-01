"""Evaluation script: run AgentBridge on three sample repositories and record real measurements.

Records per repo: file counts, function counts, processing time, and the share of codebase text
that is (or, without an API key, would be) sent to the LLM. It measures *cost/coverage*, not
accuracy - there is no ground truth for "correct" agent candidates, so none is claimed.

Usage (from agentbridge/):
    backend/.venv/bin/python eval/evaluate.py                 # default 3 repos
    backend/.venv/bin/python eval/evaluate.py --repos small=https://github.com/x/y
Outputs eval/results/results.json and eval/results/results.md.
"""

import argparse
import dataclasses
import json
import os
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from agentbridge.config import get_settings  # noqa: E402
from agentbridge.pipeline import build_playbook, run_analysis  # noqa: E402
from agentbridge.storage import Storage, new_id  # noqa: E402

DEFAULT_REPOS = {
    "small": "https://github.com/pallets/itsdangerous",
    "medium": "https://github.com/httpie/cli",
    "large": "https://github.com/django/django",
}


def evaluate(label: str, source: str, settings, storage: Storage) -> dict:
    rid = new_id()
    print(f"[{label}] analysing {source} (report {rid}) ...", flush=True)
    report = run_analysis(rid, source, settings, storage)
    if report.status != "completed":
        print(f"[{label}] FAILED: {report.error}", flush=True)
        return {"label": label, "source": source, "report_id": rid, "status": report.status, "error": report.error}
    pb = build_playbook(rid, settings, storage)
    s, t, b, u = report.stats, report.timings, report.llm_budget, pb.llm_usage
    codebase = b["codebase_chars"] or 1
    row = {
        "label": label,
        "source": source,
        "commit": report.commit,
        "report_id": rid,
        "status": report.status,
        "source_files": s["source_files"],
        "python_files": s["python_files"],
        "parse_errors": s["parse_errors"],
        "functions": s["functions"],
        "classes": s["classes"],
        "python_loc": s["python_loc"],
        "candidates": s["candidates"],
        "rejected_with_signals": s["rejected_with_signals"],
        "cyclic_components": s["cyclic_components"],
        "fetch_s": t.get("resolve_s", 0.0),
        "analysis_s": round(t["total_s"] - t.get("resolve_s", 0.0), 3),
        "total_s": t["total_s"],
        "codebase_chars": b["codebase_chars"],
        "slice_chars": b["slice_chars"],
        "summary_chars": b["summary_chars"],
        "slices": b["slices"],
        "omitted_candidates": b["omitted_candidates"],
        "pct_code_text_sent": b["pct_codebase_text_sent"],
        "pct_incl_summary": round(100 * (b["slice_chars"] + b["summary_chars"]) / codebase, 2),
        "playbook_mode": pb.mode,
        "llm_called": u.get("llm_called", False),
        "llm_latency_s": u.get("latency_s"),
        "prompt_chars": u.get("prompt_chars") or u.get("prompt_chars_if_sent"),
        "frameworks": pb.framework_counts,
        "source_unchanged": report.source_unchanged,
    }
    print(f"[{label}] done: {row['python_files']} py files, {row['functions']} functions, "
          f"{row['candidates']} candidates, {row['analysis_s']}s analysis, {row['pct_code_text_sent']}% sent", flush=True)
    return row


def to_markdown(meta: dict, rows: list[dict]) -> str:
    lines = [
        f"Run: {meta['run_at']} · Python {meta['python']} · {meta['platform']} · "
        f"COMPLEXITY_THRESHOLD={meta['complexity_threshold']} · LLM configured: {meta['llm_configured']} · "
        f"1-min load avg at start: {meta['load_avg_1m_at_start']} (single run; wall-clock times are noisy)",
        "",
        "| Repo | Commit | Python files | Functions | LOC | Candidates | Analysis time (s) | Fetch (s) "
        "| Code text sent to LLM | incl. structure summary | Playbook mode |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in rows:
        if r.get("status") != "completed":
            lines.append(f"| {r['label']}: {r['source']} | — | failed: {r.get('error')} |||||||||")
            continue
        name = r["source"].replace("https://github.com/", "")
        lines.append(
            f"| {r['label']}: {name} | `{(r['commit'] or '')[:10]}` | {r['python_files']:,} | {r['functions']:,} "
            f"| {r['python_loc']:,} | {r['candidates']} | {r['analysis_s']} | {r['fetch_s']} "
            f"| {r['pct_code_text_sent']}% ({r['slice_chars']:,} / {r['codebase_chars']:,} chars) "
            f"| {r['pct_incl_summary']}% | {r['playbook_mode']} |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repos", nargs="*", help="label=url pairs (default: small/medium/large samples)")
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data", help="where reports/playbooks are written")
    ap.add_argument("--out", type=Path, default=ROOT / "eval" / "results")
    args = ap.parse_args()

    repos = dict(r.split("=", 1) for r in args.repos) if args.repos else DEFAULT_REPOS
    settings = dataclasses.replace(get_settings(), data_dir=args.data_dir.resolve())
    storage = Storage(settings.data_dir)
    meta = {
        "run_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.machine()}",
        "complexity_threshold": settings.complexity_threshold,
        "llm_configured": bool(settings.gemini_api_key),
        "gemini_model": settings.gemini_model,
        "load_avg_1m_at_start": round(os.getloadavg()[0], 1),
    }
    rows = [evaluate(label, url, settings, storage) for label, url in repos.items()]

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.json").write_text(json.dumps({"meta": meta, "results": rows}, indent=2))
    md = to_markdown(meta, rows)
    (args.out / "results.md").write_text(md)
    print("\n" + md)


if __name__ == "__main__":
    main()
