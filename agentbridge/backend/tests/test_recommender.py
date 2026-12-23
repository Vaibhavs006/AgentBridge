import dataclasses
import json

import pytest

from agentbridge.analysis.dependency_graph import DependencyGraph
from agentbridge.capability.heuristics import HeuristicDetector
from agentbridge.config import get_settings
from agentbridge.pipeline import build_playbook, run_analysis
from agentbridge.recommendation.llm_client import LLMClient, LLMError, LLMQuotaError, build_prompt, quota_wait
from agentbridge.recommendation.recommender import Recommender, keep_previous_reviews, needs_review
from agentbridge.recommendation.slices import SliceCollector
from agentbridge.storage import Storage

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


class FlakyBackend:
    """Answers for whichever functions are in the prompt; fails on the listed call numbers."""

    def __init__(self, fail_on: set[int]) -> None:
        self.calls, self.fail_on = 0, fail_on

    def generate(self, prompt: str, system: str, model: str, timeout_s: int) -> str:
        self.calls += 1
        if self.calls in self.fail_on:
            raise RuntimeError("503 overloaded")
        ids = [ln.split("function_id: ")[1] for ln in prompt.splitlines() if ln.startswith("### function_id: ")]
        return json.dumps({"summary": f"batch {self.calls}", "recommendations": [_rec(i) for i in ids]})


def _batched(cands, bundle, fail_on=frozenset(), **kw):
    llm = LLMClient(api_key=None, backend=FlakyBackend(set(fail_on)), retries=0)
    return Recommender(llm, max_batch_chars=1, **kw).build("r", "src", cands, bundle)


def test_all_candidates_are_reviewed_in_batches(sample_modules) -> None:
    cands, bundle = _inputs(sample_modules)
    pb = _batched(cands, bundle)
    assert pb.llm_usage["batches"] == 2 and pb.llm_usage["reviewed_by_llm"] == 2
    assert all(e.framework_source == "llm" for e in pb.entries)
    assert pb.summary == "batch 1 batch 2" and pb.warnings == []


def test_one_failed_batch_keeps_the_other(sample_modules) -> None:
    cands, bundle = _inputs(sample_modules)
    pb = _batched(cands, bundle, fail_on={1})
    assert pb.mode == "llm+heuristics" and pb.llm_usage["reviewed_by_llm"] == 1
    assert sorted(e.framework_source for e in pb.entries) == ["heuristic", "llm"]
    assert "1 of 2" in pb.warnings[0]


def test_batch_limit_is_reported(sample_modules) -> None:
    cands, bundle = _inputs(sample_modules)
    pb = _batched(cands, bundle, max_batches=1)
    assert pb.llm_usage["reviewed_by_llm"] == 1 and "MAX_LLM_BATCHES=1" in pb.warnings[0]


def test_failed_rerun_never_erases_earlier_reviews(sample_modules) -> None:
    cands, bundle = _inputs(sample_modules)
    good = _batched(cands, bundle)
    kept = keep_previous_reviews(_batched(cands, bundle, fail_on={1, 2}), good)
    assert kept.mode == "llm+heuristics" and all(e.framework_source == "llm" for e in kept.entries)
    assert "Includes 2 LLM review(s) from an earlier run" in kept.warnings[0] and "503" in kept.warnings[0]


def test_rejected_function_without_steps_gets_no_agent_steps(sample_modules) -> None:
    cands, bundle = _inputs(sample_modules)
    rec = _rec(PROC, "none", suitable=False) | {"refactoring_steps": [], "agent_role": "None"}
    backend = FakeBackend(json.dumps({"summary": "s", "recommendations": [rec]}))
    pb = Recommender(LLMClient(api_key=None, backend=backend)).build("r", "src", cands, bundle)
    entry = next(e for e in pb.entries if e.function_id == PROC)
    assert entry.refactoring_steps[0].startswith("No agent recommended")


def test_rerun_only_sends_unreviewed_functions(sample_root, tmp_path) -> None:
    settings = dataclasses.replace(get_settings(), data_dir=tmp_path, max_prompt_slice_chars=1)
    storage = Storage(tmp_path)
    assert run_analysis("0123456789ab", str(sample_root), settings, storage).status == "completed"

    def build(fail_on):
        backend = FlakyBackend(fail_on)
        return build_playbook("0123456789ab", settings, storage, LLMClient(None, backend=backend, retries=0)), backend

    first, _ = build({2})
    assert first.llm_usage["reviewed_by_llm"] == 1
    second, backend = build(set())
    assert backend.calls == 1 and second.llm_usage["reviewed_by_llm"] == 2 and second.fallback_reason is None
    third, _ = build({1, 2})                                # everything failed: nothing is lost
    assert third.llm_usage["reviewed_by_llm"] == 2 and third.mode == "llm+heuristics"


class _Quota(Exception):
    code = 429

    def __init__(self, quota_id: str, delay: str) -> None:
        self.details = {"error": {"details": [{"violations": [{"quotaId": quota_id}]}, {"retryDelay": delay}]}}


def test_quota_errors_wait_or_stop(sample_modules, monkeypatch) -> None:
    assert quota_wait(_Quota("RequestsPerMinute", "12s")) == 13
    assert quota_wait(_Quota("RequestsPerDayPerProject", "12s")) == float("inf")
    assert quota_wait(RuntimeError("x")) is None
    slept: list[float] = []
    monkeypatch.setattr("agentbridge.recommendation.llm_client.time.sleep", slept.append)
    _, bundle = _inputs(sample_modules)
    for quota, calls in (("RequestsPerMinute", 3), ("RequestsPerDay", 1)):
        backend = FakeBackend(_Quota(quota, "2s"))
        with pytest.raises(LLMQuotaError if quota == "RequestsPerDay" else LLMError):
            LLMClient(None, backend=backend, retries=2).recommend(bundle, {})
        assert len(backend.prompts) == calls
    assert slept == [3.0, 3.0]


def test_backup_model_takes_over_when_daily_quota_is_gone(sample_modules) -> None:
    cands, bundle = _inputs(sample_modules)
    used_up = FakeBackend(_Quota("RequestsPerDay", "3600s"))

    def main():
        return LLMClient(None, "big", backend=used_up)

    pb = Recommender(main(), 1, backup=LLMClient(None, "small", backend=FlakyBackend(set()))).build("r", "s", cands, bundle)
    assert len(used_up.prompts) == 1                          # the exhausted model is asked only once
    assert pb.llm_usage["reviewed_by_llm"] == 2 and {e.reviewed_by for e in pb.entries} == {"small"}
    assert pb.model == "small" and pb.quota_resets_at
    assert all(e.by_backup and needs_review(e) for e in pb.entries)   # the main model will be asked again

    pb = Recommender(main(), 1).build("r", "s", cands, bundle)
    assert pb.mode == "heuristics-only" and pb.quota_resets_at and "used up" in pb.fallback_reason
