"""Machine-learning layer: a logistic-regression classifier over static-analysis features.

Training lives in eval/train_classifier.py (scikit-learn). The trained model is a small JSON file of
means, scales and coefficients, so scoring here needs no ML library and every prediction can be
explained by the features that pushed it up or down.
"""

import json
import logging
import math
from pathlib import Path

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

MODEL_PATH = Path(__file__).with_name("model.json")

IO_CATEGORIES = ("http", "database", "cloud", "cache", "queue", "messaging", "payments", "network", "llm")
FEATURES: tuple[str, ...] = (
    "complexity_log", "loc_log", "calls_log", "params", "is_async", "is_method",
    "name_orchestration", "class_orchestration", "messy_text", "text_library", "io_libraries", "module_io",
    *(f"io_{c}" for c in IO_CATEGORIES),
    "fan_in_log", "fan_out_log", "in_cycle", "highly_coupled",
)


class TrainedModel(BaseModel):
    features: list[str]
    mean: list[float]
    scale: list[float]
    coef: list[float]
    intercept: float
    threshold: float = 0.5
    label_source: str = Field(description="who produced the training labels: 'human' or an LLM model name")
    trained_on: int
    trained_at: str

    def _terms(self, x: dict[str, float]) -> dict[str, float]:
        return {
            f: c * (x.get(f, 0.0) - m) / s
            for f, m, s, c in zip(self.features, self.mean, self.scale, self.coef, strict=True)
        }

    def predict(self, x: dict[str, float]) -> float:
        z = self.intercept + sum(self._terms(x).values())
        return 1 / (1 + math.exp(-max(-60.0, min(60.0, z))))

    def top_factors(self, x: dict[str, float], n: int = 3) -> list[str]:
        terms = sorted(self._terms(x).items(), key=lambda kv: -abs(kv[1]))[:n]
        return [f"{name} {'raises' if v > 0 else 'lowers'} it" for name, v in terms if abs(v) > 0.05]


def load_model(path: Path = MODEL_PATH) -> TrainedModel | None:
    if not path.is_file():
        return None
    try:
        return TrainedModel.model_validate_json(path.read_text())
    except (ValueError, json.JSONDecodeError):
        logger.exception("Ignoring unreadable ML model %s", path)
        return None
