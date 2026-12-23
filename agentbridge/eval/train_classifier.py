"""Train and evaluate the agent-candidate classifier.

    backend/.venv/bin/python eval/train_classifier.py                  # human labels if enough, else LLM labels
    backend/.venv/bin/python eval/train_classifier.py --source human

Predictions are always made on repositories the model was not trained on (leave-one-repository-out).
Scores are weighted back to all scored functions. With LLM labels the scores measure agreement with that
LLM, NOT accuracy; only human labels can support an accuracy claim.
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import cohen_kappa_score, precision_recall_fscore_support
from sklearn.model_selection import LeaveOneGroupOut
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from agentbridge.ml.labels import load_labels, load_sample  # noqa: E402
from agentbridge.ml.model import FEATURES, MODEL_PATH, TrainedModel  # noqa: E402

MIN_PER_CLASS = 10
MIN_F1 = 0.5          # a model that does worse than this, or than the rules, is not shipped
LABELS, OUT = ROOT / "eval" / "labels", ROOT / "eval" / "results"


def models() -> dict:
    return {
        "Logistic regression": make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", alpha=3.3, max_iter=2000)),
        "Random forest": RandomForestClassifier(300, class_weight="balanced_subsample", min_samples_leaf=3, random_state=0),
    }


def consensus(rows: list) -> tuple[dict[str, bool], int]:
    """Majority label per function; ties are dropped because the reviewers disagree."""
    votes: dict[str, list[bool]] = {}
    for r in rows:
        votes.setdefault(r.item_id, []).append(r.label)
    out = {k: sum(v) * 2 > len(v) for k, v in votes.items() if sum(v) * 2 != len(v)}
    return out, len(votes) - len(out)


def kappa(rows: list) -> dict | None:
    by: dict[str, dict[str, bool]] = {}
    for r in rows:
        by.setdefault(r.reviewer, {})[r.item_id] = r.label
    names = sorted(by, key=lambda n: -len(by[n]))[:2]
    if len(names) < 2:
        return None
    both = sorted(set(by[names[0]]) & set(by[names[1]]))
    if len(both) < 10:
        return None
    a, b = [by[names[0]][i] for i in both], [by[names[1]][i] for i in both]
    return {"reviewers": names, "functions": len(both), "agreement": round(float(np.mean(np.equal(a, b))), 3),
            "cohen_kappa": round(float(cohen_kappa_score(a, b)), 3)}


def score(y, pred, w) -> dict:
    p, r, f, _ = precision_recall_fscore_support(y, pred, average="binary", sample_weight=w, zero_division=0)
    return {"precision": round(float(p), 3), "recall": round(float(r), 3), "f1": round(float(f), 3),
            "tp": int((pred & y).sum()), "fp": int((pred & ~y).sum()), "fn": int((~pred & y).sum()), "tn": int((~pred & ~y).sum())}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", choices=["auto", "human", "llm"], default="auto")
    args = ap.parse_args()
    sample = {i.item_id: i for i in load_sample(LABELS)}
    rows = [r for r in load_labels(LABELS) if r.item_id in sample]

    def usable(source: str) -> bool:
        votes = list(consensus([r for r in rows if r.source == source])[0].values())
        return min(votes.count(True), votes.count(False)) >= MIN_PER_CLASS if votes else False

    source = args.source if args.source != "auto" else ("human" if usable("human") else "llm")
    chosen = [r for r in rows if r.source == source]
    labels, ties = consensus(chosen)
    items = [sample[k] for k in sorted(labels)]
    y = np.array([labels[i.item_id] for i in items], dtype=bool)
    result: dict = {
        "date": date.today().isoformat(), "label_source": source, "reviewers": sorted({r.reviewer for r in chosen}),
        "meaning": "accuracy against human labels" if source == "human" else "agreement with an LLM, not accuracy",
        "functions": len(items), "suitable": int(y.sum()), "ties_dropped": ties,
        "by_repository": {g: [int(sum(labels[i.item_id] for i in items if i.repo == g)), sum(i.repo == g for i in items)]
                          for g in sorted({i.repo for i in items})},
        "reviewer_agreement": kappa(chosen) if source == "human" else None, "scores": {},
    }
    if items:
        w = np.array([i.weight for i in items])
        result["scores"]["Rules (score >= 4)"] = score(y, np.array([i.rule_candidate for i in items]), w)
    if usable(source):
        x = np.array([[i.features[f] for f in FEATURES] for i in items])
        groups = np.array([i.repo for i in items])
        for name, model in models().items():
            pred = np.zeros(len(y), dtype=bool)
            for train, test in LeaveOneGroupOut().split(x, y, groups):
                if len(set(y[train])) == 2:
                    pred[test] = model.fit(x[train], y[train]).predict(x[test])
            result["scores"][name] = score(y, pred, w)
        f1, rules = result["scores"]["Logistic regression"]["f1"], result["scores"]["Rules (score >= 4)"]["f1"]
        good = f1 >= MIN_F1 and f1 > rules
        result["model"] = "saved" if good else f"trained but NOT used: F1 {f1} (needs at least {MIN_F1} and better than the rules)"
    if usable(source) and good:
        final = models()["Logistic regression"].fit(x, y)
        scaler, reg = final[0], final[1]
        MODEL_PATH.write_text(TrainedModel(
            features=list(FEATURES), mean=[round(float(v), 5) for v in scaler.mean_], scale=[round(float(v), 5) for v in scaler.scale_],
            coef=[round(float(v), 5) for v in reg.coef_[0]], intercept=round(float(reg.intercept_[0]), 5),
            label_source="human" if source == "human" else result["reviewers"][0], trained_on=len(y), trained_at=result["date"],
        ).model_dump_json(indent=1) + "\n")
    elif not usable(source):
        result["model"] = f"not trained: needs at least {MIN_PER_CLASS} suitable and {MIN_PER_CLASS} unsuitable functions"

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"classifier_{source}.json").write_text(json.dumps(result, indent=1))
    lines = [f"Labels: {source} ({', '.join(result['reviewers']) or 'none yet'}) on {len(items)} functions, {int(y.sum())} judged suitable. "
             f"Scores show **{result['meaning']}**. Each repository was predicted by a model trained only on the others.", "",
             "| Method | Precision | Recall | F1 | TP / FP / FN / TN |", "|---|---:|---:|---:|---|"]
    lines += [f"| {n} | {s['precision']} | {s['recall']} | {s['f1']} | {s['tp']} / {s['fp']} / {s['fn']} / {s['tn']} |" for n, s in result["scores"].items()]
    lines += ["", f"Model: {result['model']}."]
    (OUT / f"classifier_{source}.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines)); print(result["by_repository"], result["reviewer_agreement"])


if __name__ == "__main__":
    main()
