"""Layer 3 - Capability analysis: rule-based detection of agent-integration candidates.

Every decision is explainable: each candidate carries the signals that fired, their weights,
a verdict, a risk level with reasons, and a plain-language explanation.
"""

import builtins
import re
from typing import Literal

from pydantic import BaseModel, Field

from agentbridge.analysis.dependency_graph import ModuleMetrics
from agentbridge.analysis.models import FunctionInfo, ModuleInfo

ORCHESTRATION_KEYWORDS: tuple[str, ...] = (
    "process", "manager", "workflow", "run", "execute", "generate", "analyze", "service", "task",
)
# keyword -> token prefixes that count as a match ("processing", "executor", "analyse", ...)
_KEYWORD_STEMS: dict[str, tuple[str, ...]] = {
    "process": ("process",), "manager": ("manage",), "workflow": ("workflow",), "run": ("run",),
    "execute": ("execut",), "generate": ("generat",), "analyze": ("analyz", "analys"),
    "service": ("service",), "task": ("task",),
}
_FALSE_FRIENDS = {"runtime", "rune", "runes"}

IO_LIBRARIES: dict[str, str] = {
    "requests": "http", "httpx": "http", "boto3": "cloud", "sqlalchemy": "database",
    "redis": "cache", "openai": "llm", "anthropic": "llm", "google": "cloud",
}
_SIDE_EFFECT_CATEGORIES = {"database", "cloud", "cache"}

WEIGHTS = {
    "orchestration_name": 2,
    "orchestration_class": 1,
    "external_io_direct": 3,
    "external_io_module": 1,
    "high_complexity": 3,
    "moderate_complexity": 1,
    "high_call_fanout": 1,
}
CANDIDATE_MIN_SCORE = 4
CALL_FANOUT_MIN = 8

Verdict = Literal["candidate", "rejected"]
Risk = Literal["low", "medium", "high"]
Framework = Literal["LangGraph", "CrewAI", "PydanticAI"]


class Signal(BaseModel):
    kind: str
    detail: str
    weight: int


class Assessment(BaseModel):
    function_id: str
    name: str
    qualname: str
    module: str
    file: str
    lineno: int
    end_lineno: int
    signature: str
    complexity: int
    loc: int
    signals: list[Signal] = Field(default_factory=list)
    score: int = 0
    verdict: Verdict = "rejected"
    rejection_reason: str | None = None
    risk_level: Risk = "low"
    risk_reasons: list[str] = Field(default_factory=list)
    io_libraries: list[str] = Field(default_factory=list)
    suggested_framework: Framework | None = None
    framework_reason: str | None = None
    explanation: str = ""


def split_identifier(name: str) -> list[str]:
    """'processOrderV2' / 'process_order_v2' -> ['process', 'order', 'v2']."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name.strip("_"))
    return [t.lower() for t in re.split(r"[\s_]+", spaced) if t]


def orchestration_keywords(name: str) -> list[str]:
    hits: list[str] = []
    for tok in split_identifier(name):
        if tok in _FALSE_FRIENDS:
            continue
        for kw, stems in _KEYWORD_STEMS.items():
            if any(tok.startswith(s) for s in stems) and kw not in hits:
                hits.append(kw)
    return hits


_BUILTIN_NAMES = frozenset(dir(builtins))


def meaningful_calls(calls: list[str]) -> list[str]:
    """Calls that plausibly coordinate other code: drop builtins/exceptions and chained call results."""
    return [c for c in calls if c not in _BUILTIN_NAMES and "()" not in c]


def is_test_file(path: str) -> bool:
    parts = path.split("/")
    name = parts[-1]
    return (
        any(p in ("tests", "test", "testing") for p in parts[:-1])
        or name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"
    )


class HeuristicDetector:
    def __init__(
        self,
        complexity_threshold: int = 20,
        io_libraries: dict[str, str] | None = None,
        min_score: int = CANDIDATE_MIN_SCORE,
    ) -> None:
        self.threshold = complexity_threshold
        self.moderate = max(2, complexity_threshold // 2)
        self.io_libraries = io_libraries or IO_LIBRARIES
        self.min_score = min_score
        self.internal_packages: set[str] = set()   # top-level names that belong to the analysed repo

    # ---- helpers -------------------------------------------------------------------------------

    def _io_aliases(self, module: ModuleInfo) -> dict[str, str]:
        """Local names bound (at module level) to an IO library -> library top-level name."""
        out: dict[str, str] = {}
        for imp in module.imports:
            if imp.in_function or imp.level:
                continue
            for local, target in imp.aliases.items():
                top = target.split(".")[0]
                if top in self.io_libraries and top not in self.internal_packages:
                    out[local] = top
        return out

    def _function_io(self, fn: FunctionInfo, module: ModuleInfo, aliases: dict[str, str]) -> set[str]:
        libs = {aliases[n] for n in fn.referenced_names if n in aliases}
        # imports inside the function body
        for imp in module.imports:
            if (imp.in_function and fn.lineno <= imp.lineno <= fn.end_lineno
                    and imp.top_level in self.io_libraries and imp.top_level not in self.internal_packages):
                libs.add(imp.top_level)
        return libs

    # ---- main ----------------------------------------------------------------------------------

    def assess_function(
        self, fn: FunctionInfo, module: ModuleInfo, metrics: ModuleMetrics | None = None,
        aliases: dict[str, str] | None = None,
    ) -> Assessment:
        aliases = self._io_aliases(module) if aliases is None else aliases
        cc = fn.complexity or 1
        a = Assessment(
            function_id=fn.id, name=fn.name, qualname=fn.qualname, module=fn.module, file=fn.file,
            lineno=fn.lineno, end_lineno=fn.end_lineno, signature=fn.signature, complexity=cc, loc=fn.loc,
        )

        name_hits = orchestration_keywords(fn.name)
        if name_hits:
            a.signals.append(Signal(kind="orchestration_name", weight=WEIGHTS["orchestration_name"],
                                    detail=f"function name contains {', '.join(repr(k) for k in name_hits)}"))
        elif fn.class_name and (class_hits := orchestration_keywords(fn.class_name)):
            a.signals.append(Signal(kind="orchestration_class", weight=WEIGHTS["orchestration_class"],
                                    detail=f"method of class {fn.class_name} ({', '.join(class_hits)})"))

        io_direct = self._function_io(fn, module, aliases)
        a.io_libraries = sorted(io_direct)
        if io_direct:
            cats = sorted({self.io_libraries[x] for x in io_direct})
            a.signals.append(Signal(kind="external_io_direct", weight=WEIGHTS["external_io_direct"],
                                    detail=f"uses {', '.join(sorted(io_direct))} ({', '.join(cats)}) in its body"))
        else:
            module_io = sorted(set(aliases.values()))
            if module_io:
                a.signals.append(Signal(kind="external_io_module", weight=WEIGHTS["external_io_module"],
                                        detail=f"its module imports {', '.join(module_io)}"))

        if cc >= self.threshold:
            a.signals.append(Signal(kind="high_complexity", weight=WEIGHTS["high_complexity"],
                                    detail=f"cyclomatic complexity {cc} >= threshold {self.threshold}"))
        elif cc >= self.moderate:
            a.signals.append(Signal(kind="moderate_complexity", weight=WEIGHTS["moderate_complexity"],
                                    detail=f"cyclomatic complexity {cc} >= {self.moderate} (half the threshold)"))

        fanout = len(meaningful_calls(fn.calls))
        if fanout >= CALL_FANOUT_MIN:
            a.signals.append(Signal(kind="high_call_fanout", weight=WEIGHTS["high_call_fanout"],
                                    detail=f"calls {fanout} distinct non-builtin functions (coordinates other code)"))

        a.score = sum(s.weight for s in a.signals)
        a.rejection_reason = self._hard_rejection(fn, io_direct)
        if a.rejection_reason is None and a.score < self.min_score:
            a.rejection_reason = f"signal score {a.score} is below the candidate minimum of {self.min_score}"
        a.verdict = "candidate" if a.rejection_reason is None else "rejected"

        self._assign_risk(a, metrics, io_direct)
        if a.verdict == "candidate":
            self._assign_framework(a, fn, name_hits, io_direct)
        a.explanation = self._explain(a)
        return a

    def _hard_rejection(self, fn: FunctionInfo, io_direct: set[str]) -> str | None:
        if is_test_file(fn.file):
            return "test code is not a modernization target"
        if fn.name.startswith("__") and fn.name.endswith("__") and fn.name != "__call__":
            return "dunder/special method - wrapping it with an agent would change object semantics"
        if fn.loc <= 3 and not io_direct:
            return "trivial function (3 lines or fewer, no external I/O) - not worth an agent"
        return None

    def _assign_risk(self, a: Assessment, metrics: ModuleMetrics | None, io_direct: set[str]) -> None:
        points = 0
        if a.complexity >= self.threshold:
            points += 2
            a.risk_reasons.append(f"high complexity ({a.complexity}) makes behaviour-preserving changes hard")
        elif a.complexity >= self.moderate:
            points += 1
            a.risk_reasons.append(f"moderate complexity ({a.complexity})")
        if metrics is not None:
            if metrics.highly_coupled:
                points += 2
                a.risk_reasons.append(f"module is highly coupled (fan-in {metrics.fan_in}, fan-out {metrics.fan_out})")
            elif metrics.fan_in >= 3:
                points += 1
                a.risk_reasons.append(f"{metrics.fan_in} internal modules depend on this module")
            if metrics.in_cycle:
                points += 1
                a.risk_reasons.append("module is part of a circular import")
        side_effects = sorted(x for x in io_direct if self.io_libraries[x] in _SIDE_EFFECT_CATEGORIES)
        if side_effects:
            points += 1
            a.risk_reasons.append(f"performs side-effecting I/O ({', '.join(side_effects)})")
        a.risk_level = "high" if points >= 4 else "medium" if points >= 2 else "low"
        if not a.risk_reasons:
            a.risk_reasons.append("self-contained, low complexity")

    def _assign_framework(self, a: Assessment, fn: FunctionInfo, name_hits: list[str], io_direct: set[str]) -> None:
        workflowish = {"workflow", "process", "manager", "execute", "run"} & set(name_hits)
        if a.complexity >= self.moderate or (workflowish and len(meaningful_calls(fn.calls)) >= CALL_FANOUT_MIN):
            a.suggested_framework = "LangGraph"
            a.framework_reason = ("branching, multi-step control flow maps well onto an explicit state graph "
                                  "with checkpoints and human-in-the-loop interrupts")
        elif len(io_direct) >= 2 and {"analyze", "generate", "task", "service"} & set(name_hits):
            a.suggested_framework = "CrewAI"
            a.framework_reason = ("combines several external sources for an analysis/generation task, which can be "
                                  "split across cooperating role-based agents")
        else:
            a.suggested_framework = "PydanticAI"
            a.framework_reason = ("a single, bounded step with typed inputs/outputs - a validated, typed agent call "
                                  "is the least invasive fit")

    def _explain(self, a: Assessment) -> str:
        where = f"`{a.qualname}` ({a.file}:{a.lineno})"
        reasons = "; ".join(s.detail for s in a.signals) or "no signals fired"
        if a.verdict == "candidate":
            return (f"{where} is a candidate (score {a.score}): {reasons}. Risk is {a.risk_level} because "
                    f"{'; '.join(a.risk_reasons)}. Suggested framework: {a.suggested_framework}.")
        return f"{where} was rejected: {a.rejection_reason}. Signals seen: {reasons}."

    def detect(self, modules: list[ModuleInfo], metrics: dict[str, ModuleMetrics] | None = None) -> list[Assessment]:
        """Assess every function; return those with at least one signal (candidates first, by score)."""
        metrics = metrics or {}
        # If the repo *is* e.g. `requests`, its own imports are not external I/O.
        self.internal_packages = {m.module.split(".")[0] for m in modules if m.module}
        results: list[Assessment] = []
        for m in modules:
            aliases = self._io_aliases(m)
            for fn in m.functions:
                a = self.assess_function(fn, m, metrics.get(m.file), aliases)
                if a.signals:
                    results.append(a)
        results.sort(key=lambda x: (x.verdict != "candidate", -x.score, -x.complexity, x.function_id))
        return results
