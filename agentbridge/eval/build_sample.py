"""Draw a stratified random sample of functions for labelling.

Per repository: rule candidates, near misses (score 2-3) and other scored functions. Each item stores
how many functions it stands for, so results can be weighted back to the whole repository. Test code,
special methods and trivial functions are excluded: the rules never recommend those by design.

    backend/.venv/bin/python eval/build_sample.py            # ~150 functions from 6 repositories
"""

import argparse
import json
import random
import shutil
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
from agentbridge.ingestion.repo_source import resolve_source  # noqa: E402
from agentbridge.recommendation.slices import SliceCollector  # noqa: E402

REPOS = [
    "django-helpdesk/django-helpdesk", "paperless-ngx/paperless-ngx", "mealie-recipes/mealie",
    "documenso/documenso", "spring-projects/spring-petclinic", "httpie/cli",
    # text-heavy projects, where agents are more likely to fit
    "invoice-x/invoice2data", "frappe/helpdesk", "dgtlmoon/changedetection.io",
]
PER_STRATUM = {"candidate": 14, "near_miss": 8, "other": 5}


def sample_repo(repo: str) -> tuple[list[dict], dict[str, str]]:
    threshold = get_settings().complexity_threshold
    tmp = Path(tempfile.mkdtemp(prefix="agentbridge-"))
    src = resolve_source(f"https://github.com/{repo}", tmp / "repo")
    try:
        parsed = parse_codebase(FileScanner(src.root).scan())
        for p in parsed:
            ComplexityCalculator().annotate(p)
        infos = [p.info for p in parsed]
        sources = {p.info.file: p.source for p in parsed}
        metrics = {m.file: m for m in DependencyGraph().build(infos).metrics}
        strata: dict[str, list] = {k: [] for k in PER_STRATUM}
        for a in HeuristicDetector(threshold).detect(infos, metrics):
            if a.verdict == "candidate":
                strata["candidate"].append(a)
            elif (a.rejection_reason or "").startswith("signal score"):
                strata["near_miss" if a.score >= 2 else "other"].append(a)
        rng = random.Random(f"agentbridge:{repo}")
        items, code = [], {}
        for name, pool in strata.items():
            pool.sort(key=lambda a: a.function_id)
            chosen = rng.sample(pool, min(PER_STRATUM[name], len(pool)))
            for a in chosen:
                item_id = f"{repo}#{a.function_id}"
                items.append({
                    "item_id": item_id, "repo": repo, "commit": src.commit, "function_id": a.function_id,
                    "language": a.language, "signature": a.signature[:300],
                    "url": f"https://github.com/{repo}/blob/{src.commit}/{a.file}#L{a.lineno}-L{a.end_lineno}",
                    "stratum": name, "weight": round(len(pool) / len(chosen), 3), "rule_score": a.score,
                    "rule_candidate": a.verdict == "candidate", "features": a.features,
                })
                code[item_id] = SliceCollector().extract(a, sources[a.file]).code
        return items, code
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repos", nargs="*", default=REPOS)
    ap.add_argument("--force", action="store_true", help="replace an existing sample")
    ap.add_argument("--add", action="store_true", help="add --repos to the existing sample and keep its labels valid")
    args = ap.parse_args()
    labels_dir, code_dir = ROOT / "eval" / "labels", get_settings().data_dir / "labelling"
    if (labels_dir / "sample.json").exists() and not (args.force or args.add):
        sys.exit("eval/labels/sample.json exists. Labels refer to it; pass --force to replace it.")
    items: list[dict] = []
    code: dict[str, str] = {}
    if args.add:
        items = json.loads((labels_dir / "sample.json").read_text())
        code = json.loads((code_dir / "code.json").read_text())
        args.repos = [r for r in args.repos if r not in {i["repo"] for i in items}]
    with ProcessPoolExecutor(max_workers=3) as pool:
        for repo, (i, c) in zip(args.repos, pool.map(sample_repo, args.repos), strict=True):
            items += i
            code |= c
            print(repo, {s: sum(x["stratum"] == s for x in i) for s in PER_STRATUM}, flush=True)
    random.Random(7).shuffle(items)
    code_dir.mkdir(parents=True, exist_ok=True)
    (labels_dir / "sample.json").write_text(json.dumps(items, indent=1))
    (code_dir / "code.json").write_text(json.dumps(code))
    print("sampled", len(items), "functions")


if __name__ == "__main__":
    main()
