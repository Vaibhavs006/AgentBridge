import ast

import pytest

from agentbridge.recommendation.codegen import NotRecommended, generate_scaffold
from agentbridge.recommendation.recommender import PlaybookEntry


def entry(framework="LangGraph", **kw) -> PlaybookEntry:
    base = dict(
        function_id="a.py::OrderManager.process", qualname="OrderManager.process", file="a.py", lineno=3,
        signature="def process(self, order) -> bool:", complexity=5, risk_level="low", risk_reasons=[],
        heuristic_score=5, heuristic_signals=[], heuristic_framework=framework, recommended=True, framework=framework,
        framework_source="llm", agent_role='Decide "refunds" {safely} \\ """now"""', rationale="r",
        integration_pattern="shadow", refactoring_steps=[],
    )
    return PlaybookEntry(**(base | kw))


@pytest.mark.parametrize("framework", ["LangGraph", "CrewAI", "PydanticAI"])
def test_scaffold_is_valid_python(framework) -> None:
    s = generate_scaffold(entry(framework), "gemini-x")
    tree = ast.parse(s.code)
    assert "order_manager_process_agent" in {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    assert s.filename == "order_manager_process_agent.py" and 'MODEL = "gemini-x"' in s.code
    assert "value: bool" in s.code and "Mode.SHADOW" in s.code


def test_unknown_return_type_falls_back_to_str() -> None:
    assert "value: str" in generate_scaffold(entry(signature="def f(x) -> Order:"), "m").code


def test_non_python_original_is_noted() -> None:
    e = entry(language="java", signature="public String process(Order o)")
    assert "The original is java" in generate_scaffold(e, "m").code


def test_no_scaffold_when_agent_not_recommended() -> None:
    with pytest.raises(NotRecommended):
        generate_scaffold(entry(recommended=False), "m")
