"""Label the sample with Gemini. These are machine labels ("weak supervision"), not ground truth.

They are stored with source=llm and the model name, and every report keeps them apart from human labels.

    backend/.venv/bin/python eval/label_with_llm.py
"""

import json
import logging
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from agentbridge.config import get_settings  # noqa: E402
from agentbridge.ml.labels import Label, add_labels, load_labels, load_sample  # noqa: E402
from agentbridge.recommendation.llm_client import LLMClient, LLMError  # noqa: E402
from agentbridge.recommendation.slices import CodeSlice, SliceBundle  # noqa: E402

BATCH = 10


def main() -> None:
    logging.basicConfig(level=logging.CRITICAL)
    s = get_settings()
    labels_dir = ROOT / "eval" / "labels"
    code = json.loads((s.data_dir / "labelling" / "code.json").read_text())
    done = {lb.item_id for lb in load_labels(labels_dir) if lb.source == "llm" and lb.reviewer == s.gemini_model}
    todo = [i for i in load_sample(labels_dir) if i.item_id not in done]
    llm = LLMClient(s.gemini_api_key, s.gemini_model, timeout_s=120, retries=2)

    def review(items: list) -> list[Label]:
        # No rule scores are sent, so the labels do not simply echo the heuristics.
        slices = [CodeSlice(function_id=i.item_id, file=i.function_id.split("::")[0], lineno=1, end_lineno=1,
                            signature=i.signature, code=code[i.item_id], chars=0, language=i.language) for i in items]
        ids = {i.item_id for i in items}
        try:
            response, _ = llm.recommend(SliceBundle(slices=slices, structure_summary="(not provided)"), {})
        except LLMError as exc:
            print("batch failed:", str(exc)[:140], flush=True)
            return []
        return [Label(item_id=r.function_id, label=r.agent_suitable and r.framework != "none", source="llm",
                      reviewer=s.gemini_model, note=r.rationale[:300].replace("\n", " "))
                for r in response.recommendations if r.function_id in ids]

    batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
    total = yes = 0
    with ThreadPoolExecutor(2) as pool:
        for labels in pool.map(review, batches):
            add_labels(labels_dir, labels)   # saved batch by batch, so a rerun continues where this stopped
            total, yes = total + len(labels), yes + sum(x.label for x in labels)
            print(f"{total}/{len(todo)} labelled, {yes} suitable", flush=True)


if __name__ == "__main__":
    main()
