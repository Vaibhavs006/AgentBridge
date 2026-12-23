"""Layer 4c - Recommender: merge LLM output with heuristic signals into a Modernization Playbook.

If the LLM is unavailable or returns invalid output, the playbook is built from heuristics only
and explicitly marked as such (mode="heuristics-only" + fallback_reason).
"""

import logging
from collections import Counter
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

from agentbridge.capability.heuristics import Assessment, Signal
from agentbridge.recommendation.llm_client import (
    SYSTEM_INSTRUCTIONS,
    LLMClient,
    LLMError,
    LLMQuotaError,
    LLMRecommendation,
    build_prompt,
)
from agentbridge.recommendation.slices import SliceBundle

logger = logging.getLogger(__name__)

GUARDRAILS = [
    "The original source code is never modified; every change below adds new code next to it.",
    "New agent paths ship behind a feature flag that defaults to OFF.",
    "Run the agent in shadow mode (original result is returned, agent result only logged) before promoting it.",
    "Keep a one-switch rollback to the original implementation.",
]


class PlaybookEntry(BaseModel):
    function_id: str
    qualname: str
    file: str
    lineno: int
    language: str = "python"
    signature: str
    complexity: int
    risk_level: str
    risk_reasons: list[str]
    heuristic_score: int
    heuristic_signals: list[Signal]
    heuristic_framework: str | None
    recommended: bool
    framework: str
    framework_source: Literal["llm", "heuristic"]
    agent_role: str
    rationale: str
    integration_pattern: str
    refactoring_steps: list[str]
    risks: list[str] = Field(default_factory=list)
    confidence: float | None = None          # only set by the LLM; heuristics do not claim a confidence
    llm_agrees_with_heuristic: bool | None = None
    slice_sent_to_llm: bool = False
    by_backup: bool = False                  # reviewed by the smaller backup model; worth a second look
    reviewed_by: str | None = None           # model that reviewed this function, if any


class Playbook(BaseModel):
    report_id: str
    source: str
    created_at: str
    mode: Literal["llm+heuristics", "heuristics-only"]
    fallback_reason: str | None = None
    model: str | None = None
    summary: str
    guardrails: list[str] = Field(default_factory=lambda: list(GUARDRAILS))
    entries: list[PlaybookEntry] = Field(default_factory=list)
    framework_counts: dict[str, int] = Field(default_factory=dict)
    llm_usage: dict = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    quota_resets_at: str | None = None       # set when a daily LLM quota stopped this run


def _flag_name(a: Assessment) -> str:
    return "agentbridge." + a.qualname.replace(".<locals>.", ".").lower()


def heuristic_steps(a: Assessment) -> list[str]:
    ret = a.signature.split("->")[-1].rstrip(":").strip() if "->" in a.signature else "its current return value"
    io = ", ".join(a.io_libraries) or "its collaborators"
    steps = [
        f"Write characterization tests that pin the current behaviour of `{a.qualname}` "
        f"(inputs, return value, and calls to {io}); use mocks for external I/O.",
        f"Create a new module (e.g. `agents/{a.name}_agent.py`) exposing a function with the same signature "
        f"`{a.signature.rstrip(':')}` - do not edit `{a.file}`.",
    ]
    if a.suggested_framework == "LangGraph":
        steps.append(
            f"Model the branches of `{a.name}` as LangGraph nodes over a typed state mirroring its parameters; "
            "call the original function as a deterministic fallback node and add a checkpointer."
        )
    elif a.suggested_framework == "CrewAI":
        steps.append(
            f"Define one CrewAI agent per data source ({io}) plus an analyst agent; expose the existing helpers "
            "as tools rather than re-implementing them."
        )
    else:
        steps.append(
            f"Define a Pydantic output model matching {ret} and a PydanticAI Agent with that result type; "
            "register existing I/O helpers as tools."
        )
    steps.append(
        f"Wire the agent in via the AgentBridge shadow wrapper with flag `{_flag_name(a)}` (default off), "
        "logging disagreements between the agent and the original."
    )
    if a.risk_level == "high":
        steps.append("Because risk is high, keep the agent advisory (read-only) until shadow results are reviewed by the owning team.")
    steps.append("Promote to primary only after shadow agreement meets an agreed threshold; keep the rollback switch.")
    return steps


class Recommender:
    def __init__(self, llm: LLMClient | None, max_batch_chars: int = 60_000, max_batches: int = 20,
                 backup: LLMClient | None = None) -> None:
        self.llm = llm
        self.backup = backup            # takes over when the main model has no daily quota left
        self.reviewers: dict[str, str] = {}
        self.max_batch_chars = max_batch_chars
        self.max_batches = max_batches

    @staticmethod
    def _context(c: Assessment) -> dict:
        return {
            "score": c.score, "complexity": c.complexity, "risk": c.risk_level,
            "signals": [s.detail for s in c.signals], "heuristic_framework": c.suggested_framework,
        }

    def _heuristic_entry(self, c: Assessment, sent: bool) -> PlaybookEntry:
        return PlaybookEntry(
            function_id=c.function_id, qualname=c.qualname, file=c.file, lineno=c.lineno, language=c.language, signature=c.signature,
            complexity=c.complexity, risk_level=c.risk_level, risk_reasons=c.risk_reasons,
            heuristic_score=c.score, heuristic_signals=c.signals, heuristic_framework=c.suggested_framework,
            recommended=True, framework=c.suggested_framework or "PydanticAI", framework_source="heuristic",
            agent_role=f"Assist or automate the work currently done by `{c.qualname}`.",
            rationale=c.framework_reason or "", integration_pattern="shadow",
            refactoring_steps=heuristic_steps(c), risks=list(c.risk_reasons), slice_sent_to_llm=sent,
        )

    def _merge(self, c: Assessment, rec: LLMRecommendation) -> PlaybookEntry:
        entry = self._heuristic_entry(c, sent=True)
        entry.recommended = rec.agent_suitable and rec.framework != "none"
        entry.framework = rec.framework
        entry.framework_source = "llm"
        entry.reviewed_by = self.reviewers.get(c.function_id)
        entry.by_backup = self.backup is not None and entry.reviewed_by == self.backup.model
        entry.agent_role = rec.agent_role
        entry.rationale = rec.rationale
        entry.integration_pattern = rec.integration_pattern
        if entry.recommended:
            entry.refactoring_steps = rec.refactoring_steps or entry.refactoring_steps
        else:
            # The LLM advises against an agent: never show agent-adding template steps.
            entry.refactoring_steps = rec.refactoring_steps or [
                f"No agent recommended: keep `{c.qualname}` as deterministic code (see rationale)."
            ]
        if rec.agent_role.strip().lower() in ("", "none", "n/a"):
            entry.agent_role = "None (deterministic code is the better fit)"
            if entry.recommended:
                entry.agent_role = f"Assist or automate the work currently done by `{c.qualname}`."
        entry.risks = list(dict.fromkeys(c.risk_reasons + rec.risks))
        entry.confidence = max(0.0, min(1.0, rec.confidence))
        entry.llm_agrees_with_heuristic = rec.framework == c.suggested_framework
        return entry

    def build(self, report_id: str, source: str, candidates: list[Assessment], bundle: SliceBundle) -> Playbook:
        cands = [c for c in candidates if c.verdict == "candidate"]
        batches, left_out = bundle.batches(self.max_batch_chars, self.max_batches)
        sent_ids = {s.function_id for b in batches for s in b.slices}
        contexts = {c.function_id: self._context(c) for c in cands}
        warnings: list[str] = []
        usage: dict = {**bundle.stats()}
        llm_recs: dict[str, LLMRecommendation] = {}
        summary = ""
        fallback_reason: str | None = None
        model: str | None = None
        llm_called = False
        quota_resets_at: str | None = None
        self.reviewers = {}

        if not cands:
            fallback_reason = "no candidates were found, so the LLM was not called"
        elif self.llm is None or not self.llm.available:
            fallback_reason = "LLM not configured (GEMINI_API_KEY is not set)"
        else:
            model = self.llm.model
            llm_called = True
            summaries: list[str] = []
            errors: list[str] = []
            usage.update({"prompt_chars": 0, "latency_s": 0.0, "attempts": 0})
            active = self.llm
            for n, batch in enumerate(batches, 1):
                batch_ids = {s.function_id for s in batch.slices}
                try:
                    batch_context = {i: contexts[i] for i in batch_ids if i in contexts}
                    try:
                        response, u = active.recommend(batch, batch_context)
                    except LLMQuotaError as exc:
                        quota_resets_at = exc.resets_at
                        if self.backup is None or active is self.backup:
                            errors.append(str(exc))
                            break           # every further request would fail too
                        logger.warning("%s; continuing with %s", exc, self.backup.model)
                        active = self.backup
                        response, u = active.recommend(batch, batch_context)
                except LLMError as exc:   # one failed batch must not discard the others
                    logger.error("LLM batch %d/%d failed for report %s: %s", n, len(batches), report_id, exc)
                    errors.append(str(exc))
                    if not llm_recs and len(errors) >= 2:
                        logger.error("Two batches failed with no success; skipping the remaining %d", len(batches) - n)
                        break
                    continue
                for key in ("prompt_chars", "latency_s", "attempts"):
                    usage[key] = round(usage[key] + u.get(key, 0), 2)
                summaries.append(response.summary)
                for rec in response.recommendations:
                    if rec.function_id in batch_ids:
                        llm_recs[rec.function_id] = rec
                        self.reviewers[rec.function_id] = active.model
                    else:
                        logger.warning("LLM returned unknown function_id %r for report %s; ignored", rec.function_id, report_id)
            summary = " ".join(summaries)
            model = active.model
            usage["model"] = model
            usage["failed_batches"] = len(errors)
            if errors and llm_recs:
                warnings.append(f"{len(errors)} of {len(batches)} LLM request(s) failed; the functions in them are heuristics-only.")
            if not llm_recs:
                fallback_reason = (f"LLM call failed: {errors[0]}" if errors
                                   else "LLM response contained no recommendations for the submitted candidates")
        if left_out:
            warnings.append(f"{len(left_out)} candidate(s) were not sent because MAX_LLM_BATCHES={self.max_batches} was reached.")

        # Prompts are sized even when the LLM is not called, so the cost is always measurable.
        if not llm_recs:
            for key in ("prompt_chars", "latency_s", "attempts"):
                usage.pop(key, None)
            if batches:
                usage["prompt_chars_if_sent"] = sum(len(build_prompt(b, contexts)) + len(SYSTEM_INSTRUCTIONS) for b in batches)
        usage["batches"] = len(batches)
        usage["llm_called"] = llm_called
        usage["reviewed_by_llm"] = len(llm_recs)

        entries = [
            self._merge(c, llm_recs[c.function_id]) if c.function_id in llm_recs
            else self._heuristic_entry(c, sent=c.function_id in sent_ids)
            for c in cands
        ]
        entries.sort(key=lambda e: (not e.recommended, -e.heuristic_score, -e.complexity))
        mode: Literal["llm+heuristics", "heuristics-only"] = "llm+heuristics" if llm_recs else "heuristics-only"
        if not summary:
            counts = Counter(e.framework for e in entries)
            summary = (
                f"Heuristics-only playbook: {len(entries)} candidate function(s) identified"
                + (f" ({', '.join(f'{k}: {v}' for k, v in counts.most_common())})" if counts else "")
                + ". Recommendations come from rule-based signals and have not been reviewed by an LLM."
            )
        return Playbook(
            report_id=report_id, source=source, created_at=datetime.now(UTC).isoformat(),
            mode=mode, fallback_reason=fallback_reason if mode == "heuristics-only" else None,
            model=model if mode == "llm+heuristics" else None, summary=summary, entries=entries,
            framework_counts=dict(Counter(e.framework for e in entries if e.recommended)), llm_usage=usage,
            warnings=warnings, quota_resets_at=quota_resets_at,
        )


def needs_review(e: PlaybookEntry) -> bool:
    return e.framework_source != "llm" or e.by_backup


def keep_previous_reviews(new: Playbook, old: Playbook) -> Playbook:
    """Reuse earlier LLM reviews for functions the new run could not get reviewed.

    A report is immutable, so an earlier review of the same function in it is still valid.
    """
    previous = {e.function_id: e for e in old.entries if e.framework_source == "llm"}
    kept = 0
    for i, e in enumerate(new.entries):
        if e.framework_source == "heuristic" and e.function_id in previous:
            prev = previous[e.function_id].model_copy()
            prev.reviewed_by = prev.reviewed_by or old.model
            new.entries[i] = prev
            kept += 1
    if not kept:
        return new
    reason = f" This run's request failed: {new.fallback_reason}." if new.fallback_reason else ""
    new.warnings.append(f"Includes {kept} LLM review(s) from an earlier run.{reason}")
    if new.mode == "heuristics-only":
        new.mode, new.fallback_reason = "llm+heuristics", None
        new.model, new.summary = old.model, old.summary
        new.llm_usage = old.llm_usage
    new.llm_usage["reviewed_by_llm"] = sum(e.framework_source == "llm" for e in new.entries)
    new.entries.sort(key=lambda e: (not e.recommended, -e.heuristic_score, -e.complexity))
    new.framework_counts = dict(Counter(e.framework for e in new.entries if e.recommended))
    return new
