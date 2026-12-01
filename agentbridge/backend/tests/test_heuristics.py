from agentbridge.analysis.ast_parser import ASTParser
from agentbridge.analysis.complexity import ComplexityCalculator
from agentbridge.analysis.dependency_graph import DependencyGraph
from agentbridge.capability.heuristics import (
    HeuristicDetector,
    is_test_file,
    orchestration_keywords,
    split_identifier,
)


def _detect(sample_modules, threshold: int = 20):
    infos = [p.info for p in sample_modules.values()]
    graph = DependencyGraph().build(infos)
    return {a.function_id: a for a in HeuristicDetector(threshold).detect(infos, {m.file: m for m in graph.metrics})}


def test_identifier_splitting_and_keywords() -> None:
    assert split_identifier("processOrderV2") == ["process", "order", "v2"]
    assert split_identifier("__run_nightly_task") == ["run", "nightly", "task"]
    assert orchestration_keywords("run_nightly_task") == ["run", "task"]
    assert orchestration_keywords("OrderManager") == ["manager"]
    assert orchestration_keywords("analyse_logs") == ["analyze"]
    assert orchestration_keywords("runtime_config") == []
    assert orchestration_keywords("format_price") == []


def test_is_test_file() -> None:
    assert is_test_file("pkg/tests/test_x.py")
    assert is_test_file("test_mod.py") and is_test_file("mod_test.py") and is_test_file("a/conftest.py")
    assert not is_test_file("pkg/contest.py")


def test_process_order_is_candidate(sample_modules) -> None:
    res = _detect(sample_modules)
    a = res["sample_app/orders.py::OrderManager.process_order"]
    assert a.verdict == "candidate"
    kinds = {s.kind for s in a.signals}
    assert kinds == {"orchestration_name", "external_io_direct", "moderate_complexity"}
    assert a.score == 2 + 3 + 1
    assert a.io_libraries == ["requests"]
    # moderate complexity + module in a cycle -> medium
    assert a.risk_level == "medium"
    assert any("circular" in r for r in a.risk_reasons)
    assert a.suggested_framework == "LangGraph"
    assert "candidate" in a.explanation and "process" in a.explanation


def test_llm_call_function_gets_pydanticai(sample_modules) -> None:
    a = _detect(sample_modules)["sample_app/reports.py::generate_summary"]
    assert a.verdict == "candidate"
    assert a.io_libraries == ["openai"]
    assert a.suggested_framework == "PydanticAI"
    assert a.risk_level == "low"


def test_rejections_are_explained(sample_modules) -> None:
    res = _detect(sample_modules)
    # naming only -> below minimum score
    nightly = res["sample_app/reports.py::run_nightly_task"]
    assert nightly.verdict == "rejected" and "below the candidate minimum" in nightly.rejection_reason
    # dunder method in an IO module
    rep = res["sample_app/orders.py::OrderManager.__repr__"]
    assert rep.verdict == "rejected" and "dunder" in rep.rejection_reason
    # test code is never a target, even with orchestration naming and IO imports
    t = res["sample_app/tests/test_orders.py::test_process_order_runs_workflow"]
    assert t.verdict == "rejected" and "test code" in t.rejection_reason
    # functions with no signals at all are not reported
    assert "sample_app/utils.py::format_price" not in res


def test_high_complexity_threshold_is_configurable(sample_modules) -> None:
    a = _detect(sample_modules, threshold=10)["sample_app/orders.py::OrderManager.process_order"]
    assert "high_complexity" in {s.kind for s in a.signals}
    assert a.score == 2 + 3 + 3


def test_function_level_import_counts_as_io() -> None:
    src = "def fetch_task(url):\n    import httpx\n    r = httpx.get(url)\n    r.raise_for_status()\n    return r.json()\n"
    parsed = ASTParser().parse_source(src, "m.py", "m")
    ComplexityCalculator().annotate(parsed)
    a = HeuristicDetector().assess_function(parsed.info.functions[0], parsed.info)
    assert a.io_libraries == ["httpx"]
    assert a.verdict == "candidate"   # naming (2) + direct io (3)


def test_aliased_import_is_resolved() -> None:
    src = "import requests as rq\n\ndef sync_users(ids):\n    for i in ids:\n        rq.get(i)\n    return len(ids)\n"
    parsed = ASTParser().parse_source(src, "m.py", "m")
    ComplexityCalculator().annotate(parsed)
    a = HeuristicDetector().assess_function(parsed.info.functions[0], parsed.info)
    assert a.io_libraries == ["requests"]
    assert a.verdict == "rejected"    # direct io (3) alone is below 4


def test_internal_package_named_like_io_library_is_not_io() -> None:
    src = "import requests.utils\n\ndef process_batch(xs):\n    out = []\n    for x in xs:\n        out.append(requests.utils.quote(x))\n    return out\n"
    parsed = ASTParser().parse_source(src, "requests/sessions.py", "requests.sessions")
    ComplexityCalculator().annotate(parsed)
    res = HeuristicDetector().detect([parsed.info])
    assert all(a.io_libraries == [] for a in res)
    assert all(s.kind != "external_io_module" for a in res for s in a.signals)
