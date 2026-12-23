"""Orchestrates layers 1-4 into a stored report and playbook."""

import logging
import time
from collections import Counter
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from agentbridge.analysis.codebase import parse_codebase
from agentbridge.analysis.complexity import ComplexityCalculator
from agentbridge.analysis.dependency_graph import DependencyGraph, GraphSummary
from agentbridge.capability.heuristics import Assessment, HeuristicDetector
from agentbridge.config import Settings
from agentbridge.ingestion.file_scanner import FileScanner, fingerprint_tree
from agentbridge.ingestion.repo_source import resolve_source
from agentbridge.recommendation.llm_client import LLMClient
from agentbridge.recommendation.recommender import Playbook, Recommender, keep_previous_reviews, needs_review
from agentbridge.recommendation.slices import SliceBundle, SliceCollector
from agentbridge.storage import Storage

logger = logging.getLogger(__name__)

# Keep report JSON small enough for the browser on very large repos; totals are always in `stats`.
MAX_FUNCTION_ROWS = 5_000
MAX_REJECTED_ROWS = 1_000


class FunctionRow(BaseModel):
    id: str
    qualname: str
    file: str
    lineno: int
    complexity: int
    rank: str
    loc: int


class AnalysisReport(BaseModel):
    id: str
    source: str
    source_kind: str | None = None
    commit: str | None = None
    status: Literal["running", "completed", "failed"] = "running"
    stage: Literal["download", "read", "score"] = "download"   # shown as progress in the UI
    error: str | None = None
    created_at: str
    completed_at: str | None = None
    settings: dict[str, Any] = Field(default_factory=dict)
    stats: dict[str, Any] = Field(default_factory=dict)
    timings: dict[str, float] = Field(default_factory=dict)
    functions: list[FunctionRow] = Field(default_factory=list)
    files: list[dict[str, Any]] = Field(default_factory=list)
    graph: GraphSummary = Field(default_factory=GraphSummary)
    candidates: list[Assessment] = Field(default_factory=list)
    rejected: list[Assessment] = Field(default_factory=list)
    parse_errors: list[dict[str, str]] = Field(default_factory=list)
    llm_budget: dict[str, Any] = Field(default_factory=dict)
    source_unchanged: bool | None = None


def _now() -> str:
    return datetime.now(UTC).isoformat()


class _Timer:
    def __init__(self) -> None:
        self.timings: dict[str, float] = {}
        self._t = time.perf_counter()
        self._start = self._t

    def lap(self, name: str) -> None:
        now = time.perf_counter()
        self.timings[name] = round(now - self._t, 3)
        self._t = now

    def total(self) -> None:
        self.timings["total_s"] = round(time.perf_counter() - self._start, 3)


def run_analysis(report_id: str, source: str, settings: Settings, storage: Storage) -> AnalysisReport:
    """Run layers 1-3 (+ slice collection) and persist the report. Never raises; failures are recorded."""
    report = AnalysisReport(
        id=report_id, source=source, created_at=_now(),
        settings={"complexity_threshold": settings.complexity_threshold, "gemini_model": settings.gemini_model},
    )
    storage.save("reports", report_id, report.model_dump(mode="json"))
    resolved = None
    timer = _Timer()

    def enter(stage: Literal["read", "score"]) -> None:
        report.stage = stage
        storage.save("reports", report_id, report.model_dump(mode="json"))

    try:
        resolved = resolve_source(source, storage.workspace(report_id), settings.clone_timeout_seconds)
        report.source_kind, report.commit = resolved.kind, resolved.commit
        timer.lap("resolve_s")
        enter("read")

        scan = FileScanner(resolved.root).scan()
        before = fingerprint_tree(resolved.root, scan.files)
        timer.lap("scan_s")

        parsed = parse_codebase(scan)
        timer.lap("parse_s")
        enter("score")

        calc = ComplexityCalculator()
        file_cx = [calc.annotate(p) for p in parsed]
        timer.lap("complexity_s")

        infos = [p.info for p in parsed]
        graph = DependencyGraph().build(infos)
        timer.lap("graph_s")

        assessments = HeuristicDetector(settings.complexity_threshold).detect(
            infos, {m.file: m for m in graph.metrics}
        )
        timer.lap("heuristics_s")

        bundle = SliceCollector(settings.max_slice_chars).collect(
            assessments, {p.info.file: p.source for p in parsed}, infos
        )
        timer.lap("slices_s")

        report.source_unchanged = fingerprint_tree(resolved.root, scan.files) == before
        if not report.source_unchanged:
            logger.error("Source tree changed during analysis of %s (report %s)", source, report_id)

        all_fns = [f for i in infos for f in i.functions]
        report.functions = sorted(
            (FunctionRow(id=f.id, qualname=f.qualname, file=f.file, lineno=f.lineno,
                         complexity=f.complexity or 1, rank=f.complexity_rank or "A", loc=f.loc) for f in all_fns),
            key=lambda r: -r.complexity,
        )[:MAX_FUNCTION_ROWS]
        report.files = sorted((fc.__dict__ for fc in file_cx), key=lambda d: -d["max"])
        report.graph = graph
        report.candidates = [a for a in assessments if a.verdict == "candidate"]
        rejected = [a for a in assessments if a.verdict == "rejected"]
        report.rejected = rejected[:MAX_REJECTED_ROWS]
        report.parse_errors = [{"file": i.file, "error": i.parse_error} for i in infos if i.parse_error]
        report.llm_budget = bundle.stats()
        report.stats = {
            "source_files": len(scan.files),
            "python_files": len(scan.python_files),
            "analysed_files": len(parsed),
            "analysed_languages": dict(Counter(i.language for i in infos)),
            "language_counts": scan.language_counts,
            "ignored_entries": scan.ignored_count,
            "oversized_files": len(scan.oversized),
            "parse_errors": len(report.parse_errors),
            "functions": len(all_fns),
            "classes": sum(len(i.classes) for i in infos),
            "loc": sum(i.loc for i in infos),
            "python_loc": sum(i.loc for i in infos if i.language == "python"),
            "code_chars": bundle.codebase_chars,
            "internal_import_edges": len(graph.edges),
            "cyclic_components": len(graph.cyclic_components),
            "highly_coupled_modules": sum(1 for m in graph.metrics if m.highly_coupled),
            "candidates": len(report.candidates),
            "rejected_with_signals": len(rejected),
            "functions_listed": len(report.functions),
            "rejected_listed": len(report.rejected),
        }
        storage.save("slices", report_id, bundle.model_dump(mode="json"))
        report.status = "completed"
    except Exception as exc:
        logger.exception("Analysis failed for report %s (source=%s)", report_id, source)
        report.status = "failed"
        report.error = f"{type(exc).__name__}: {exc}"
    finally:
        if resolved is not None:
            resolved.cleanup()   # delete our private clone; local folders are never deleted
        timer.total()
        report.timings = timer.timings
        report.completed_at = _now()
        storage.save("reports", report_id, report.model_dump(mode="json"))
    return report


def build_playbook(report_id: str, settings: Settings, storage: Storage, llm: LLMClient | None = None) -> Playbook:
    report = AnalysisReport.model_validate(storage.load("reports", report_id))
    if report.status != "completed":
        raise ValueError(f"Report {report_id} is {report.status}; cannot build a playbook")
    bundle = SliceBundle.model_validate(storage.load("slices", report_id))
    backup = None
    if llm is None:
        llm = LLMClient(settings.gemini_api_key, settings.gemini_model, settings.llm_timeout_seconds)
        if settings.gemini_fallback_model and settings.gemini_fallback_model != settings.gemini_model:
            backup = LLMClient(settings.gemini_api_key, settings.gemini_fallback_model, settings.llm_timeout_seconds)
    previous = None
    if storage.exists("playbooks", report_id):
        previous = Playbook.model_validate(storage.load("playbooks", report_id))
        reviewed = {e.function_id for e in previous.entries if not needs_review(e)}
        missing = [s for s in bundle.slices if s.function_id not in reviewed]
        if reviewed and missing:   # resume: only ask about functions that have no review yet
            bundle = bundle.model_copy(update={"slices": missing, "slice_chars": sum(s.chars for s in missing)})
    playbook = Recommender(llm, settings.max_prompt_slice_chars, settings.max_llm_batches, backup).build(
        report_id, report.source, report.candidates, bundle
    )
    if previous is not None:   # a failed LLM call must never erase a good playbook
        playbook = keep_previous_reviews(playbook, previous)
    storage.save("playbooks", report_id, playbook.model_dump(mode="json"))
    return playbook
