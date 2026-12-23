"""Sample of functions to label, and the labels people (or an LLM) gave them.

sample.json holds ids, features and links, but no source code, so it can be shared.
The code shown on the labelling page stays in data/labelling/ on this computer.
"""

import csv
import json
import threading
from datetime import date
from pathlib import Path

from pydantic import BaseModel, Field

_LOCK = threading.Lock()
FIELDS = ("item_id", "label", "source", "reviewer", "date", "note")


class SampleItem(BaseModel):
    item_id: str                     # "<repo>#<function_id>"
    repo: str
    commit: str | None = None
    function_id: str
    language: str
    signature: str
    url: str | None = None
    stratum: str                     # "candidate" | "near_miss" | "other"
    weight: float                    # how many functions of the repo this item stands for
    rule_score: int
    rule_candidate: bool
    features: dict[str, float] = Field(default_factory=dict)


class Label(BaseModel):
    item_id: str
    label: bool                      # True: an LLM agent would genuinely help here
    source: str                      # "human" or "llm"
    reviewer: str                    # person's name, or model name
    date: str = Field(default_factory=lambda: date.today().isoformat())
    note: str = ""


def load_sample(labels_dir: Path) -> list[SampleItem]:
    path = labels_dir / "sample.json"
    return [SampleItem.model_validate(x) for x in json.loads(path.read_text())] if path.is_file() else []


def load_labels(labels_dir: Path) -> list[Label]:
    path = labels_dir / "labels.csv"
    if not path.is_file():
        return []
    with path.open(newline="", encoding="utf-8") as fh:
        rows = [Label(**{**r, "label": r["label"] == "yes"}) for r in csv.DictReader(fh)]
    latest = {(r.item_id, r.source, r.reviewer): r for r in rows}   # a later answer replaces an earlier one
    return list(latest.values())


def add_labels(labels_dir: Path, labels: list[Label]) -> None:
    path = labels_dir / "labels.csv"
    labels_dir.mkdir(parents=True, exist_ok=True)
    with _LOCK, path.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, FIELDS)
        if fh.tell() == 0:
            writer.writeheader()
        for lb in labels:
            writer.writerow({**lb.model_dump(), "label": "yes" if lb.label else "no"})
