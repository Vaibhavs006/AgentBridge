import json

import pytest

from agentbridge.analysis.dependency_graph import DependencyGraph
from agentbridge.capability.heuristics import HeuristicDetector
from agentbridge.recommendation.llm_client import LLMClient, LLMError, build_prompt
from agentbridge.recommendation.recommender import Recommender
from agentbridge.recommendation.slices import SliceCollector

PROC = "sample_app/orders.py::OrderManager.process_order"
GEN = "sample_app/reports.py::generate_summary"


class FakeBackend:
    def __init__(self, payload: str | Exception) -> None:
        self.payload = payload
        self.prompts: list[str] = []

    def generate(self, prompt: str, system: str, model: str, timeout_s: int) -> str:
        self.prompts.append(prompt)
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


def _inputs(sample_modules):
    infos = [p.info for p in sample_modules.values()]
    graph = DependencyGraph().build(infos)
    cands = HeuristicDetector().detect(infos, {m.file: m for m in graph.metrics})
    bundle = SliceCollector().collect(cands, {p.info.file: p.source for p in sample_modules.values()}, infos)
    return cands, bundle


def _rec(fid: str, framework: str = "LangGraph", suitable: bool = True) -> dict:
    return {
        "function_id": fid, "agent_suitable": suitable, "framework": framework,
        "agent_role": "role", "rationale": "why", "integration_pattern": "shadow",
        "refactoring_steps": ["step 1", "step 2"], "risks": ["payment side effects"], "confidence": 1.4,
    }


def test_heuristics_only_when_no_key(sample_modules) -> None:
    cands, bundle = _inputs(sample_modules)
    pb = Recommender(LLMClient(api_key=None)).build("r1", "src", cands, bundle)
    assert pb.mode == "heuristics-only"
    assert "GEMINI_API_KEY" in pb.fallback_reason
    assert {e.function_id for e in pb.entries} == {PROC, GEN}
    assert all(e.framework_source == "heuristic" and e.confidence is None for e in pb.entries)
    assert pb.llm_usage["llm_called"] is False
    assert pb.llm_usage["prompt_chars_if_sent"] > bundle.slice_chars
    proc = next(e for e in pb.entries if e.function_id == PROC)
    assert any("characterization tests" in s for s in proc.refactoring_steps)
    assert any("agentbridge.ordermanager.process_order" in s for s in proc.refactoring_steps)


def test_llm_output_is_merged_with_heuristics(sample_modules) -> None:
    cands, bundle = _inputs(sample_modules)
    payload = json.dumps({
        "summary": "Two candidates.",
        "recommendations": [_rec(PROC, "LangGraph"), _rec(GEN, "none", suitable=False), _rec("made/up.py::x")],
    })
    backend = FakeBackend(payload)
    pb = Recommender(LLMClient(api_key=None, backend=backend)).build("r2", "src", cands, bundle)
    assert pb.mode == "llm+heuristics" and pb.fallback_reason is None
    assert pb.summary == "Two candidates."
    entries = {e.function_id: e for e in pb.entries}
    assert set(entries) == {PROC, GEN}                     # hallucinated id dropped
    proc = entries[PROC]
    assert proc.framework_source == "llm" and proc.llm_agrees_with_heuristic is True
    assert proc.confidence == 1.0                          # clamped
    assert proc.heuristic_signals                          # heuristic evidence kept
    assert "payment side effects" in proc.risks and any("circular" in r for r in proc.risks)
    assert entries[GEN].recommended is False
    assert not any('PydanticAI' in st or 'LangGraph' in st for st in entries[GEN].refactoring_steps)
    assert pb.entries[0].function_id == PROC               # recommended entries first
    assert pb.framework_counts == {"LangGraph": 1}
    # the prompt carries slices, not whole files
    assert "def process_order" in backend.prompts[0]
    assert "class Order:" not in backend.prompts[0]


@pytest.mark.parametrize("payload", ["not json", json.dumps({"summary": "x"}), RuntimeError("quota exceeded")])
def test_fallback_on_bad_llm_output(sample_modules, payload, caplog) -> None:
    cands, bundle = _inputs(sample_modules)
    client = LLMClient(api_key=None, backend=FakeBackend(payload), retries=0)
    pb = Recommender(client).build("r3", "src", cands, bundle)
    assert pb.mode == "heuristics-only"
    assert pb.fallback_reason.startswith("LLM call failed")
    assert pb.llm_usage["llm_called"] is True
    assert len(pb.entries) == 2
    assert any(r.levelname == "ERROR" for r in caplog.records)


def test_client_raises_without_slices(sample_modules) -> None:
    _, bundle = _inputs(sample_modules)
    bundle.slices = []
    with pytest.raises(LLMError):
        LLMClient(api_key=None, backend=FakeBackend("{}")).recommend(bundle, {})


def test_prompt_contains_signals(sample_modules) -> None:
    cands, bundle = _inputs(sample_modules)
    prompt = build_prompt(bundle, {PROC: {"signals": ["uses requests"]}})
    assert f"function_id: {PROC}" in prompt and "uses requests" in prompt
