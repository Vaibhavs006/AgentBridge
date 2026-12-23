from agentbridge.analysis.dependency_graph import DependencyGraph
from agentbridge.capability.heuristics import HeuristicDetector
from agentbridge.recommendation.slices import SliceCollector


def _setup(sample_modules):
    infos = [p.info for p in sample_modules.values()]
    graph = DependencyGraph().build(infos)
    assessments = HeuristicDetector().detect(infos, {m.file: m for m in graph.metrics})
    sources = {p.info.file: p.source for p in sample_modules.values()}
    return infos, assessments, sources


def test_slices_contain_only_candidate_functions(sample_modules) -> None:
    infos, assessments, sources = _setup(sample_modules)
    bundle = SliceCollector().collect(assessments, sources, infos)
    ids = {s.function_id for s in bundle.slices}
    assert ids == {a.function_id for a in assessments if a.verdict == "candidate"}
    assert "sample_app/orders.py::OrderManager.process_order" in ids

    proc = next(s for s in bundle.slices if s.function_id.endswith("process_order"))
    assert proc.code.lstrip().startswith("def process_order(self, order: Order, notify: bool = True) -> str:")
    assert proc.code.rstrip().endswith('return "ok"')
    # nothing outside the function leaks in: not the class header, imports, or the next function
    assert "class OrderManager" not in proc.code
    assert "import requests" not in proc.code
    assert "__repr__" not in proc.code and "def total_of" not in proc.code


def test_accounting_is_exact(sample_modules) -> None:
    infos, assessments, sources = _setup(sample_modules)
    bundle = SliceCollector().collect(assessments, sources, infos)
    assert bundle.slice_chars == sum(len(s.code) for s in bundle.slices)
    assert bundle.codebase_chars == sum(len(s) for s in sources.values())
    assert 0 < bundle.pct_codebase_sent < 100
    assert bundle.summary_chars == len(bundle.structure_summary)


def test_structure_summary_has_names_not_code(sample_modules) -> None:
    infos, assessments, sources = _setup(sample_modules)
    summary = SliceCollector().collect(assessments, sources, infos).structure_summary
    assert "sample_app/orders.py: classes=[Order(1 methods), OrderManager(3 methods)]" in summary
    assert "requests" in summary
    assert "payments.example.com" not in summary  # no code bodies


def test_long_function_is_truncated(sample_modules) -> None:
    infos, assessments, sources = _setup(sample_modules)
    sl = SliceCollector(max_slice_chars=200).collect(assessments, sources, infos).slices
    proc = next(s for s in sl if s.function_id.endswith("process_order"))
    assert proc.truncated and "truncated" in proc.code
    assert proc.chars <= 200 + 80


def test_total_budget_omits_lowest_priority(sample_modules) -> None:
    infos, assessments, sources = _setup(sample_modules)
    bundle = SliceCollector(max_total_chars=1_000).collect(assessments, sources, infos)
    assert bundle.slice_chars <= 1_000
    assert [s.function_id for s in bundle.slices] == ["sample_app/reports.py::generate_summary"]   # text + LLM + naming
    assert bundle.omitted_candidates == ["sample_app/orders.py::OrderManager.process_order"]
