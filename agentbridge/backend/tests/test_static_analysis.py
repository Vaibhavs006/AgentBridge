import ast

from conftest import FIXTURES

from agentbridge.analysis.ast_parser import ASTParser, module_name_for
from agentbridge.analysis.complexity import ComplexityCalculator, rank_for
from agentbridge.analysis.dependency_graph import DependencyGraph
from agentbridge.analysis.models import ImportInfo, ModuleInfo

# ---------------------------------------------------------------- ASTParser


def test_module_names_follow_package_layout() -> None:
    pkgs = {"src/pkg", "src/pkg/sub"}
    assert module_name_for("src/pkg/sub/mod.py", pkgs) == ("pkg.sub.mod", False)
    assert module_name_for("src/pkg/__init__.py", pkgs) == ("pkg", True)
    assert module_name_for("scripts/tool.py", pkgs) == ("tool", False)


def test_parser_extracts_functions_classes_imports(sample_modules) -> None:
    orders = sample_modules["sample_app/orders.py"].info
    assert orders.module == "sample_app.orders"
    assert orders.parse_error is None
    assert [c.name for c in orders.classes] == ["Order", "OrderManager"]
    mgr = next(c for c in orders.classes if c.name == "OrderManager")
    assert mgr.methods == ["__init__", "process_order", "__repr__"]

    by_qual = {f.qualname: f for f in orders.functions}
    assert set(by_qual) == {
        "Order.__init__", "OrderManager.__init__", "OrderManager.process_order",
        "OrderManager.__repr__", "total_of",
    }
    proc = by_qual["OrderManager.process_order"]
    assert proc.class_name == "OrderManager"
    assert proc.signature == "def process_order(self, order: Order, notify: bool=True) -> str:"
    assert "requests.post" in proc.calls
    assert "utils.is_big" in proc.calls
    assert "requests" in proc.referenced_names
    assert proc.id == "sample_app/orders.py::OrderManager.process_order"

    mods = {i.module for i in orders.imports}
    assert {"logging", "requests", "sqlalchemy.orm", "sample_app"} <= mods
    rel = next(i for i in orders.imports if i.level == 1)
    assert rel.module == "sample_app" and rel.names == ["utils"]
    assert rel.aliases == {"utils": "sample_app.utils"}


def test_parser_handles_async_and_relative_package_imports(sample_modules) -> None:
    reports = sample_modules["sample_app/reports.py"].info
    gen = next(f for f in reports.functions if f.name == "generate_summary")
    assert gen.is_async and gen.signature.startswith("async def generate_summary(")
    init = sample_modules["sample_app/__init__.py"].info
    assert init.is_package and init.imports[0].module == "sample_app.utils"


def test_parser_records_syntax_errors_without_raising() -> None:
    parsed = ASTParser().parse_source("print 'python 2'\n", "legacy.py", "legacy")
    assert parsed.tree is None
    assert parsed.info.parse_error and "SyntaxError" in parsed.info.parse_error
    assert parsed.info.functions == []


def test_parser_finds_nested_and_guarded_defs() -> None:
    src = (
        "import sys\n"
        "if sys.version_info > (3,):\n"
        "    def modern():\n        pass\n"
        "def outer():\n    def inner():\n        return 1\n    return inner\n"
        "@decorator(1)\nasync def decorated():\n    import httpx\n"
    )
    info = ASTParser().parse_source(src, "m.py", "m").info
    quals = {f.qualname for f in info.functions}
    assert quals == {"modern", "outer", "outer.<locals>.inner", "decorated"}
    dec = next(f for f in info.functions if f.name == "decorated")
    assert dec.lineno == 9 and dec.def_lineno == 10 and dec.decorators == ["decorator(1)"]
    assert any(i.module == "httpx" and i.in_function for i in info.imports)


# ---------------------------------------------------------------- ComplexityCalculator

EXPECTED_CC = {
    "straight": 1, "one_if": 2, "if_elif_else": 3, "loops_and_bools": 6, "try_except": 3,
    "comprehension_and_ternary": 4, "outer": 2, "outer.<locals>.inner": 3, "matcher": 4,
}


def test_complexity_per_function() -> None:
    src = (FIXTURES / "complexity_cases.py").read_text()
    parsed = ASTParser().parse_source(src, "complexity_cases.py", "complexity_cases")
    agg = ComplexityCalculator().annotate(parsed)
    got = {f.qualname: f.complexity for f in parsed.info.functions}
    assert got == EXPECTED_CC
    assert agg.functions == len(EXPECTED_CC)
    assert agg.max == 6 and agg.total == sum(EXPECTED_CC.values())


def test_complexity_of_fixture_method(sample_modules) -> None:
    proc = next(f for f in sample_modules["sample_app/orders.py"].info.functions if f.name == "process_order")
    # 1 + if + for + if + elif + and + except + (if + or) + (if + and) = 11
    assert proc.complexity == 11
    assert proc.complexity_rank == "C"


def test_complexity_counts_boolean_chains() -> None:
    node = ast.parse("def f(a, b, c, d):\n    return a and b and c or d\n").body[0]
    assert ComplexityCalculator().function_complexity(node) == 1 + 2 + 1


def test_rank_bands() -> None:
    assert [rank_for(s) for s in (1, 5, 6, 10, 11, 20, 21, 31, 41)] == list("AABBCCDEF")


# ---------------------------------------------------------------- DependencyGraph


def test_dependency_graph_detects_cycle(sample_modules) -> None:
    summary = DependencyGraph().build([p.info for p in sample_modules.values()])
    edges = {(e["source"], e["target"]) for e in summary.edges}
    assert ("sample_app/orders.py", "sample_app/utils.py") in edges
    assert ("sample_app/utils.py", "sample_app/orders.py") in edges
    assert ("sample_app/__init__.py", "sample_app/utils.py") in edges
    assert any(set(c) == {"sample_app.orders", "sample_app.utils"} for c in summary.cyclic_components)
    assert summary.cycles
    metrics = {m.file: m for m in summary.metrics}
    assert metrics["sample_app/orders.py"].in_cycle
    assert metrics["sample_app/orders.py"].external_imports == ["logging", "requests", "sqlalchemy"]
    assert not metrics["sample_app/reports.py"].in_cycle


def _mod(name: str, imports: list[str]) -> ModuleInfo:
    return ModuleInfo(
        module=name, file=name.replace(".", "/") + ".py",
        imports=[ImportInfo(module=i, lineno=1) for i in imports],
    )


def test_dependency_graph_flags_hub_module() -> None:
    mods = [_mod("core", [])] + [_mod(f"m{i}", ["core"]) for i in range(20)]
    summary = DependencyGraph(min_coupling=5).build(mods)
    flagged = [m.module for m in summary.metrics if m.highly_coupled]
    assert flagged == ["core"]
    core = next(m for m in summary.metrics if m.module == "core")
    assert core.fan_in == 20 and core.instability == 0.0
    assert summary.cyclic_components == []


def test_redefined_functions_get_unique_ids() -> None:
    src = (
        "class S:\n    @property\n    def auth(self):\n        return self._a\n"
        "    @auth.setter\n    def auth(self, v):\n        if v:\n            self._a = v\n"
    )
    parsed = ASTParser().parse_source(src, "s.py", "s")
    ComplexityCalculator().annotate(parsed)
    ids = [f.id for f in parsed.info.functions]
    assert ids == ["s.py::S.auth", "s.py::S.auth@L6"]
    assert [f.complexity for f in parsed.info.functions] == [1, 2]
