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
    def __init__(self, llm: LLMClient | None) -> None:
        self.llm = llm

    @staticmethod
    def _context(c: Assessment) -> dict:
        return {
            "score": c.score, "complexity": c.complexity, "risk": c.risk_level,
            "signals": [s.detail for s in c.signals], "heuristic_framework": c.suggested_framework,
        }

    def _heuristic_entry(self, c: Assessment, sent: bool) -> PlaybookEntry:
        return PlaybookEntry(
            function_id=c.function_id, qualname=c.qualname, file=c.file, lineno=c.lineno, signature=c.signature,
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
        sent_ids = {s.function_id for s in bundle.slices}
        usage: dict = {**bundle.stats()}
        llm_recs: dict[str, LLMRecommendation] = {}
        summary = ""
        fallback_reason: str | None = None
        model: str | None = None
        llm_called = False

        if not cands:
            fallback_reason = "no candidates were found, so the LLM was not called"
        elif self.llm is None or not self.llm.available:
            fallback_reason = "LLM not configured (GEMINI_API_KEY is not set)"
        else:
            model = self.llm.model
            llm_called = True
            try:
                response, llm_usage = self.llm.recommend(bundle, {c.function_id: self._context(c) for c in cands})
                usage.update(llm_usage)
                summary = response.summary
                for rec in response.recommendations:
                    if rec.function_id in sent_ids:
                        llm_recs[rec.function_id] = rec
                    else:
                        logger.warning("LLM returned unknown function_id %r for report %s; ignored", rec.function_id, report_id)
                if not llm_recs:
                    fallback_reason = "LLM response contained no recommendations for the submitted candidates"
            except LLMError as exc:
                logger.error("Falling back to heuristics-only playbook for report %s: %s", report_id, exc)
                fallback_reason = f"LLM call failed: {exc}"

        # The prompt is built even when the LLM is not called, so "% sent" is always measurable.
        if "prompt_chars" not in usage and bundle.slices:
            prompt = build_prompt(bundle, {c.function_id: self._context(c) for c in cands})
            usage["prompt_chars_if_sent"] = len(prompt) + len(SYSTEM_INSTRUCTIONS)
        usage["llm_called"] = llm_called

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
        )
