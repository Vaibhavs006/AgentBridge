"""Layer 3 - Capability analysis: rule-based detection of agent-integration candidates.

Every decision is explainable: each candidate carries the signals that fired, their weights,
a verdict, a risk level with reasons, and a plain-language explanation.
"""

import builtins
import math
import re
from typing import Literal

from pydantic import BaseModel, Field

from agentbridge.analysis.dependency_graph import ModuleMetrics
from agentbridge.analysis.models import FunctionInfo, ModuleInfo
from agentbridge.capability.libraries import BY_NAME, IO, NOT_IO, PYTHON_IO, SEPARATOR, TEXT
from agentbridge.ml.model import FEATURES, IO_CATEGORIES, TrainedModel, load_model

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

_SIDE_EFFECT_CATEGORIES = {"database", "cloud", "cache", "queue", "messaging", "payments", "network"}

# "Messy text": the name says it interprets something, and the name or a parameter says that thing is human text.
_TEXT_VERBS = {
    "parse", "parser", "extract", "extractor", "classify", "classifier", "categorize", "categorise", "summarize", "summarise",
    "summary", "translate", "interpret", "recognize", "recognise", "transcribe", "scrape", "scraper", "clean", "cleaner",
    "moderate", "detect", "tag", "ocr", "analyze", "analyse", "understand", "rewrite",
}
_TEXT_NOUNS = {
    "text", "email", "mail", "message", "comment", "content", "html", "webpage", "article", "description", "note", "review",
    "feedback", "document", "doc", "pdf", "invoice", "receipt", "resume", "cv", "letter", "transcript", "speech", "ticket",
    "complaint", "paragraph", "sentence", "language", "sentiment", "intent", "topic", "keyword", "conversation", "chat", "caption",
}

WEIGHTS = {
    "orchestration_name": 2,
    "orchestration_class": 1,
    "external_io_direct": 3,
    "external_io_module": 1,
    "high_complexity": 3,
    "moderate_complexity": 1,
    "high_call_fanout": 1,
    "messy_text": 3,
    "text_library": 2,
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
    language: str = "python"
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
    features: dict[str, float] = Field(default_factory=dict)   # inputs of the ML classifier
    ml_probability: float | None = None                        # advisory only; never changes the verdict
    ml_factors: list[str] = Field(default_factory=list)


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


def text_task(name: str, signature: str) -> tuple[str, str] | None:
    """('parse', 'email') when a function interprets human text, judging by its name and parameters."""
    words = split_identifier(name)
    verb = next((w for w in words if w in _TEXT_VERBS), None)
    if verb is None:
        return None
    inputs = [w for part in re.findall(r"\w+", signature.partition("(")[2]) for w in split_identifier(part)]
    for w in words + inputs:
        noun = w[:-1] if w.endswith("s") and w[:-1] in _TEXT_NOUNS else w
        if noun in _TEXT_NOUNS:
            return verb, noun
    return None


_BUILTIN_NAMES = frozenset(dir(builtins))


def meaningful_calls(calls: list[str]) -> list[str]:
    """Calls that plausibly coordinate other code: drop builtins/exceptions and chained call results."""
    return [c for c in calls if c not in _BUILTIN_NAMES and "()" not in c]


def is_test_file(path: str) -> bool:
    parts = path.split("/")
    name = parts[-1]
    return (
        any(p.lower() in ("tests", "test", "testing", "__tests__", "e2e", "spec") or p.endswith((".Tests", "Tests")) for p in parts[:-1])
        or name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"
        or ".test." in name or ".spec." in name or re.search(r"(Test|Tests|IT|Spec)\.(java|kt|scala|cs|php|swift)$|_(test|spec)\.(go|rb|cc|cpp|rs)$", name) is not None
    )


class HeuristicDetector:
    def __init__(
        self,
        complexity_threshold: int = 20,
        io_libraries: dict[str, str] | None = None,
        min_score: int = CANDIDATE_MIN_SCORE,
        model: TrainedModel | None = None,
    ) -> None:
        self.model = model or load_model()
        self.threshold = complexity_threshold
        self.moderate = max(2, complexity_threshold // 2)
        self.io_libraries = io_libraries or PYTHON_IO
        self.min_score = min_score
        self.internal_packages: set[str] = set()   # top-level names that belong to the analysed repo

    # ---- helpers -------------------------------------------------------------------------------

    def _libraries(self, language: str) -> dict[str, str]:
        return self.io_libraries if language == "python" else IO.get(language, {})

    def _match(self, target: str, language: str, libraries: dict[str, str] | set[str]) -> str | None:
        """Longest known library that `target` belongs to, or None."""
        if any(target == x or target.startswith(x + ".") for x in NOT_IO):
            return None
        sep = SEPARATOR.get(language, ".")
        if language in ("python", "php") and target.split(sep)[0] in self.internal_packages:
            return None
        parts = target.split(sep)
        return next((k for i in range(len(parts), 0, -1) if (k := sep.join(parts[:i])) in libraries), None)

    def _io_library(self, target: str, language: str) -> str | None:
        return self._match(target, language, self._libraries(language))

    def _aliases(self, module: ModuleInfo, libraries: dict[str, str] | set[str]) -> dict[str, str]:
        """Names in this file that stand for one of `libraries` -> library name."""
        if module.language in BY_NAME:
            return {k: k for k in libraries}
        out: dict[str, str] = {}
        if module.language == "rust":                        # crates can be used without `use`
            out = {k: k for k in libraries}
        for imp in module.imports:
            if imp.level:
                continue
            for local, target in imp.aliases.items():
                if lib := self._match(target, module.language, libraries):
                    out[local] = lib
        return out

    def _io_aliases(self, module: ModuleInfo) -> dict[str, str]:
        out = self._aliases(module.model_copy(update={"imports": [i for i in module.imports if not i.in_function]}),
                            self._libraries(module.language))
        if module.language in ("javascript", "typescript"):  # fetch() needs no import
            out["fetch"] = "fetch"
        return out

    def _function_io(self, fn: FunctionInfo, module: ModuleInfo, aliases: dict[str, str]) -> set[str]:
        libs = {aliases[n] for n in fn.referenced_names if n in aliases}
        for imp in module.imports:
            lib = self._io_library(imp.module, module.language)
            if not lib or imp.level:
                continue
            if imp.in_function and fn.lineno <= imp.lineno <= fn.end_lineno:
                libs.add(lib)
            # `import urllib.request` binds only `urllib`, so look at the dotted calls instead
            elif not imp.names and "." in lib and any(c == lib or c.startswith(lib + ".") for c in fn.calls):
                libs.add(lib)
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
            language=fn.language,
        )
        categories = self._libraries(module.language)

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
            cats = sorted({categories[x] for x in io_direct})
            a.signals.append(Signal(kind="external_io_direct", weight=WEIGHTS["external_io_direct"],
                                    detail=f"uses {', '.join(sorted(io_direct))} ({', '.join(cats)}) in its body"))
        else:
            module_io = [] if module.language in BY_NAME or module.language == "rust" else sorted(set(aliases.values()) - {"fetch"})
            if module_io:
                a.signals.append(Signal(kind="external_io_module", weight=WEIGHTS["external_io_module"],
                                        detail=f"its module imports {', '.join(module_io)}"))

        if cc >= self.threshold:
            a.signals.append(Signal(kind="high_complexity", weight=WEIGHTS["high_complexity"],
                                    detail=f"cyclomatic complexity {cc} >= threshold {self.threshold}"))
        elif cc >= self.moderate:
            a.signals.append(Signal(kind="moderate_complexity", weight=WEIGHTS["moderate_complexity"],
                                    detail=f"cyclomatic complexity {cc} >= {self.moderate} (half the threshold)"))

        if found := text_task(fn.name, fn.signature):
            a.signals.append(Signal(kind="messy_text", weight=WEIGHTS["messy_text"],
                                    detail=f"interprets human text ({found[0]} + {found[1]})"))
        text_aliases = self._aliases(module, TEXT.get(module.language, set()))
        text_libs = sorted({text_aliases[n] for n in fn.referenced_names if n in text_aliases})
        if text_libs:
            a.signals.append(Signal(kind="text_library", weight=WEIGHTS["text_library"],
                                    detail=f"uses {', '.join(text_libs)} to read text or documents"))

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
        a.features = self._features(a, fn, metrics, {categories[x] for x in io_direct})
        if self.model is not None and self._hard_rejection(fn, io_direct) is None:
            a.ml_probability = round(self.model.predict(a.features), 3)
            a.ml_factors = self.model.top_factors(a.features)
        return a

    @staticmethod
    def _features(a: Assessment, fn: FunctionInfo, metrics: ModuleMetrics | None, categories: set[str]) -> dict[str, float]:
        kinds = {s.kind for s in a.signals}
        inside = fn.signature.partition("(")[2].rpartition(")")[0]
        params = [p for p in inside.split(",") if p.strip() and p.strip() not in ("self", "cls")]
        x = {
            "complexity_log": math.log1p(a.complexity), "loc_log": math.log1p(a.loc),
            "calls_log": math.log1p(len(meaningful_calls(fn.calls))), "params": float(min(len(params), 12)),
            "is_async": float(fn.is_async), "is_method": float(fn.class_name is not None),
            "name_orchestration": float("orchestration_name" in kinds),
            "messy_text": float("messy_text" in kinds), "text_library": float("text_library" in kinds),
            "class_orchestration": float(bool(fn.class_name and orchestration_keywords(fn.class_name))),
            "io_libraries": float(len(a.io_libraries)), "module_io": float("external_io_module" in kinds),
            **{f"io_{c}": float(c in categories) for c in IO_CATEGORIES},
            "fan_in_log": math.log1p(metrics.fan_in) if metrics else 0.0,
            "fan_out_log": math.log1p(metrics.fan_out) if metrics else 0.0,
            "in_cycle": float(bool(metrics and metrics.in_cycle)),
            "highly_coupled": float(bool(metrics and metrics.highly_coupled)),
        }
        return {f: round(x[f], 4) for f in FEATURES}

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
        side_effects = sorted(x for x in io_direct if self._libraries(a.language)[x] in _SIDE_EFFECT_CATEGORIES)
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
        self.internal_packages = {m.module.split(".")[0] for m in modules if m.module and m.language in ("python", "php")}
        results: list[Assessment] = []
        for m in modules:
            aliases = self._io_aliases(m)
            for fn in m.functions:
                a = self.assess_function(fn, m, metrics.get(m.file), aliases)
                if a.signals:
                    results.append(a)
        results.sort(key=lambda x: (x.verdict != "candidate", -x.score, -x.complexity, x.function_id))
        return results
