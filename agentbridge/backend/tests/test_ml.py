import dataclasses
import json

import pytest
from fastapi.testclient import TestClient

from agentbridge.api.main import create_app
from agentbridge.capability.heuristics import HeuristicDetector
from agentbridge.config import get_settings
from agentbridge.ml.labels import Label, add_labels, load_labels
from agentbridge.ml.model import FEATURES, TrainedModel, load_model


def _model(**coef: float) -> TrainedModel:
    n = len(FEATURES)
    return TrainedModel(features=list(FEATURES), mean=[0.0] * n, scale=[1.0] * n, intercept=0.0,
                        coef=[coef.get(f, 0.0) for f in FEATURES], label_source="human", trained_on=1, trained_at="x")


def test_prediction_is_the_logistic_function() -> None:
    m = _model(io_llm=2.0)
    assert m.predict({}) == 0.5
    assert m.predict({"io_llm": 1.0}) == pytest.approx(0.8808, abs=1e-4)
    assert m.top_factors({"io_llm": 1.0}) == ["io_llm raises it"]


def test_detector_adds_features_and_advisory_probability(sample_modules) -> None:
    infos = [p.info for p in sample_modules.values()]
    plain = {a.function_id: a.verdict for a in HeuristicDetector().detect(infos)}
    res = {a.function_id: a for a in HeuristicDetector(model=_model(io_llm=9.0)).detect(infos)}
    assert {k: a.verdict for k, a in res.items()} == plain          # the model never changes a verdict
    gen = res["sample_app/reports.py::generate_summary"]
    assert set(gen.features) == set(FEATURES)
    assert gen.features["io_llm"] == 1.0 and gen.features["params"] == 2.0 and gen.ml_probability > 0.99
    assert res["sample_app/tests/test_orders.py::test_process_order_runs_workflow"].ml_probability is None


def test_unreadable_model_is_ignored(tmp_path) -> None:
    (tmp_path / "m.json").write_text("{broken")
    assert load_model(tmp_path / "m.json") is None and load_model(tmp_path / "none.json") is None


def test_latest_label_wins(tmp_path) -> None:
    for value in (True, False):
        add_labels(tmp_path, [Label(item_id="r#f", label=value, source="human", reviewer="A", note="a, \"b\"")])
    rows = load_labels(tmp_path)
    assert len(rows) == 1 and rows[0].label is False and rows[0].note == 'a, "b"'


def test_labelling_api_hides_the_tools_opinion(tmp_path) -> None:
    labels = tmp_path / "labels"
    labels.mkdir()
    item = {"item_id": "r#f", "repo": "r", "function_id": "f", "language": "python", "signature": "def f():",
            "stratum": "candidate", "weight": 1, "rule_score": 9, "rule_candidate": True}
    (labels / "sample.json").write_text(json.dumps([item]))
    c = TestClient(create_app(dataclasses.replace(get_settings(), data_dir=tmp_path / "data", labels_dir=labels)))
    task = c.get("/labelling", params={"reviewer": "Asha"}).json()
    assert task["total"] == 1 and not {"rule_score", "rule_candidate", "stratum"} & set(task["item"])
    assert c.post("/labelling", json={"item_id": "nope", "label": True, "reviewer": "Asha"}).status_code == 404
    assert c.post("/labelling", json={"item_id": "r#f", "label": True, "reviewer": "Asha"}).json() == {"saved": True}
    assert c.get("/labelling", params={"reviewer": "Asha"}).json()["item"] is None
    assert c.get("/labelling", params={"reviewer": "Ravi"}).json()["item"]["item_id"] == "r#f"   # independent reviewers
