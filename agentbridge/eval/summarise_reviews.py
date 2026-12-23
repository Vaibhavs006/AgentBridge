"""Write eval/results/business_apps.md from stored reports and playbooks.

    backend/.venv/bin/python eval/summarise_reviews.py <report_id> [...]
"""

import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(ids: list[str]) -> None:
    rows, picks = [], []
    for rid in ids:
        r = json.loads((ROOT / "data/reports" / f"{rid}.json").read_text())
        path = ROOT / "data/playbooks" / f"{rid}.json"
        entries = json.loads(path.read_text())["entries"] if path.exists() else []
        llm = [e for e in entries if e["framework_source"] == "llm"]
        yes = [e for e in llm if e["recommended"]]
        name, s, t = r["source"].removeprefix("https://github.com/"), r["stats"], r["timings"]
        langs = ", ".join(f"{k} {v}" for k, v in s["analysed_languages"].items())
        reviewed = f"{len(llm)} | {len(yes)}" if llm else "not reviewed | -"
        rows.append(f"| {name} | `{(r['commit'] or '')[:10]}` | {langs} | {s['functions']:,} | {s['candidates']} | {reviewed} "
                    f"| {r['llm_budget']['pct_codebase_text_sent']}% | {t['total_s'] - t['resolve_s']:.1f} |")
        picks += [f"- **{name}** `{e['function_id']}` ({e['framework']}): {e['rationale']}" for e in yes]
    out = [f"Written {date.today().isoformat()}. Times are single runs, several at once, without the download.", "",
           "| Repository | Commit | Files analysed | Functions | Rule candidates | Reviewed by Gemini | Judged suitable | Candidate code share | Analysis (s) |",
           "|---|---|---|---:|---:|---:|---:|---:|---:|", *rows, "", "## Judged suitable by Gemini", "",
           "These are one LLM's opinions, not verified results.", "", *picks]
    (ROOT / "eval/results/business_apps.md").write_text("\n".join(out) + "\n")
    print("\n".join(out[:12]))


if __name__ == "__main__":
    main(sys.argv[1:])
