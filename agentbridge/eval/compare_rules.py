"""Re-apply the current rules to the labelled sample and compare them with the rules used when it was drawn.

Each repository is fetched at the commit that was labelled. sample.json keeps its original strata and
weights (they describe how functions were sampled); features are refreshed for the classifier.

    backend/.venv/bin/python eval/compare_rules.py
"""

import json
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from agentbridge.analysis.codebase import parse_codebase  # noqa: E402
from agentbridge.analysis.complexity import ComplexityCalculator  # noqa: E402
from agentbridge.analysis.dependency_graph import DependencyGraph  # noqa: E402
from agentbridge.capability.heuristics import HeuristicDetector  # noqa: E402
from agentbridge.config import get_settings  # noqa: E402
from agentbridge.ingestion.file_scanner import FileScanner  # noqa: E402
from agentbridge.ml.labels import load_labels, load_sample  # noqa: E402

LABELS = ROOT / "eval" / "labels"


def assess(job: tuple[str, str]) -> tuple[str, int, dict[str, dict]]:
    repo, commit = job
    with tempfile.TemporaryDirectory(prefix="agentbridge-") as tmp:
        for cmd in (["init", "-q"], ["fetch", "-q", "--depth", "1", f"https://github.com/{repo}", commit], ["checkout", "-q", "FETCH_HEAD"]):
            subprocess.run(["git", "-C", tmp, *cmd], check=True, capture_output=True, timeout=240)
        parsed = parse_codebase(FileScanner(tmp).scan())
        for p in parsed:
            ComplexityCalculator().annotate(p)
        infos = [p.info for p in parsed]
        found = HeuristicDetector(get_settings().complexity_threshold).detect(infos, {m.file: m for m in DependencyGraph().build(infos).metrics})
        return repo, sum(a.verdict == "candidate" for a in found), {
            a.function_id: {"candidate": a.verdict == "candidate", "features": a.features} for a in found}


def main() -> None:
    from train_classifier import consensus, score   # reuse the weighted metrics

    import numpy as np

    sample = load_sample(LABELS)
    with ProcessPoolExecutor(3) as pool:
        results = {repo: (n, found) for repo, n, found in pool.map(assess, sorted({(i.repo, i.commit) for i in sample}))}
    new = {i.item_id: results[i.repo][1].get(i.function_id) for i in sample}
    lines = ["Rules before and after the messy-text signal, on the same labelled functions.", ""]
    for source, name in (("human", "People"), ("llm", "Gemini")):
        labels, _ = consensus([r for r in load_labels(LABELS) if r.source == source])
        items = [i for i in sample if i.item_id in labels]
        if len(items) < 20 or not any(labels.values()):
            lines += [f"{name}: only {len(items)} labels, too few to score.", ""]
            continue
        y, w = np.array([labels[i.item_id] for i in items]), np.array([i.weight for i in items])
        lines += [f"Labels: {name}, {len(items)} functions, {int(y.sum())} suitable.", "",
                  "| Rules | Precision | Recall | F1 | TP / FP / FN / TN |", "|---|---:|---:|---:|---|"]
        for title, pred in (("Before", [i.rule_candidate for i in items]), ("After", [bool(new[i.item_id] and new[i.item_id]["candidate"]) for i in items])):
            s = score(y, np.array(pred), w)
            lines.append(f"| {title} | {s['precision']} | {s['recall']} | {s['f1']} | {s['tp']} / {s['fp']} / {s['fn']} / {s['tn']} |")
        lines.append("")
    before = {r: round(sum(i.weight for i in sample if i.repo == r and i.stratum == "candidate")) for r in results}
    lines += ["| Repository | Candidates before | Candidates after |", "|---|---:|---:|"]
    lines += [f"| {r} | {before[r]} | {n} |" for r, (n, _) in sorted(results.items())]
    lines += ["", "The signal was designed after reading the functions Gemini liked in this same sample, so the improvement is",
              "optimistic. A fair test needs functions labelled after the rule was fixed."]
    (ROOT / "eval/results/rules_before_after.md").write_text("\n".join(lines) + "\n")
    raw = json.loads((LABELS / "sample.json").read_text())
    for item in raw:
        if new[item["item_id"]]:
            item["features"] = new[item["item_id"]]["features"]
    (LABELS / "sample.json").write_text(json.dumps(raw, indent=1))
    print("\n".join(lines)); print("not found:", sum(v is None for v in new.values()))


if __name__ == "__main__":
    main()
