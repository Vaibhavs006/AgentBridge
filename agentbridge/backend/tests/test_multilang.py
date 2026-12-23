import pytest
from conftest import FIXTURES

from agentbridge.analysis.ast_parser import ASTParser
from agentbridge.analysis.codebase import parse_codebase
from agentbridge.analysis.complexity import ComplexityCalculator
from agentbridge.analysis.dependency_graph import DependencyGraph
from agentbridge.capability.heuristics import HeuristicDetector, is_test_file
from agentbridge.ingestion.file_scanner import FileScanner
from agentbridge.recommendation.slices import SliceCollector


@pytest.fixture
def modules():
    parsed = parse_codebase(FileScanner(FIXTURES / "multilang").scan())
    for p in parsed:
        ComplexityCalculator().annotate(p)
    return {p.info.file: p for p in parsed}


def _fn(modules, file, qualname):
    return next(f for f in modules[file].info.functions if f.qualname == qualname)


def test_typescript_functions_and_complexity(modules) -> None:
    f = _fn(modules, "src/orders.ts", "OrderService.processOrder")
    assert f.complexity == 1 + 6 and f.is_async and f.class_name == "OrderService" and f.has_docstring
    assert f.signature == "async processOrder(order: any): Promise<string>"
    assert "axios.post" in f.calls
    assert _fn(modules, "src/orders.ts", "runSync").complexity == 2
    assert _fn(modules, "src/orders.ts", "runSync").signature.startswith("export const runSync = async")


def test_javascript_commonjs(modules) -> None:
    f = _fn(modules, "src/util.js", "executeQuery")
    assert f.complexity == 3          # two cases; default adds nothing
    aliases = {k: v for i in modules["src/util.js"].info.imports for k, v in i.aliases.items()}
    assert aliases == {"pg": "pg", "Q": "bullmq"}


def test_java_methods_and_package(modules) -> None:
    m = modules["src/BillingService.java"].info
    assert m.module == "com.acme.billing.BillingService"
    f = _fn(modules, "src/BillingService.java", "BillingService.processInvoices")
    assert f.complexity == 1 + 4      # for, if, &&, case
    assert "RestTemplate" in f.referenced_names   # through the `rest` field


def test_cross_language_heuristics(modules) -> None:
    res = {a.function_id: a for a in HeuristicDetector().detect([p.info for p in modules.values()])}
    ts = res["src/orders.ts::OrderService.processOrder"]
    assert ts.verdict == "candidate" and ts.io_libraries == ["axios"] and ts.language == "typescript"
    assert res["src/orders.ts::runSync"].io_libraries == ["fetch"]
    assert res["src/util.js::executeQuery"].io_libraries == ["bullmq", "pg"]
    java = res["src/BillingService.java::BillingService.processInvoices"]
    assert java.verdict == "candidate" and java.io_libraries == ["org.springframework.web.client"]


def test_relative_js_imports_become_edges(modules) -> None:
    g = DependencyGraph().build([p.info for p in modules.values()])
    assert {(e["source"], e["target"]) for e in g.edges} == {("src/orders.ts", "src/util.js")}


def test_js_slice_is_only_the_function(modules) -> None:
    infos = [p.info for p in modules.values()]
    b = SliceCollector().collect(HeuristicDetector().detect(infos), {f: p.source for f, p in modules.items()}, infos)
    sl = next(s for s in b.slices if s.function_id.endswith("runSync"))
    assert sl.code.startswith("export const runSync") and "trivial" not in sl.code


@pytest.mark.parametrize("src,libs", [
    ("import urllib.request\ndef run_it(u):\n    x = 1\n    return urllib.request.urlopen(u)\n", ["urllib.request"]),
    ("import urllib.request, urllib.parse\ndef run_it(u):\n    x = 1\n    return urllib.parse.quote(u)\n", []),
    ("from urllib.parse import quote\ndef run_it(u):\n    x = 1\n    return quote(u)\n", []),
    ("import psycopg2\ndef run_it(u):\n    x = 1\n    return psycopg2.connect(u)\n", ["psycopg2"]),
    ("from google.protobuf import message\ndef run_it(u):\n    x = 1\n    return message.Message()\n", []),
])
def test_wider_python_io_detection(src, libs) -> None:
    p = ASTParser().parse_source(src, "app/m.py", "app.m")
    ComplexityCalculator().annotate(p)
    assert HeuristicDetector().detect([p.info])[0].io_libraries == libs


def test_js_and_java_test_files() -> None:
    assert is_test_file("src/a.test.ts") and is_test_file("src/__tests__/a.js") and is_test_file("x/FooTest.java")


def test_vendored_javascript_is_skipped(tmp_path) -> None:
    for rel in ("static/jquery.translate-debug.js", "vendor/x.js", "a.min.js", "types.d.ts", "src/app.js"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("function process() { return 1; }\n")
    assert [p.info.file for p in parse_codebase(FileScanner(tmp_path).scan())] == ["src/app.js"]
