"""Layer 4a - SliceCollector: extract only candidate function bodies (+ signatures), never whole files.

Also builds a compact structural summary of the codebase (names only, no code), and accounts
for exactly how much codebase text would be sent to the LLM.
"""

import logging

from pydantic import BaseModel, Field

from agentbridge.analysis.models import ModuleInfo
from agentbridge.capability.heuristics import Assessment

logger = logging.getLogger(__name__)


class CodeSlice(BaseModel):
    function_id: str
    file: str
    lineno: int
    end_lineno: int
    signature: str
    code: str
    chars: int
    truncated: bool = False
    language: str = "python"


class SliceBundle(BaseModel):
    slices: list[CodeSlice] = Field(default_factory=list)
    structure_summary: str = ""
    omitted_candidates: list[str] = Field(default_factory=list)   # dropped by the total budget
    codebase_chars: int = 0          # all scanned Python source text
    slice_chars: int = 0             # verbatim code sent
    summary_chars: int = 0           # structural summary (derived, names only)

    def batches(self, max_chars: int, max_batches: int) -> tuple[list["SliceBundle"], list[str]]:
        """Split into request-sized bundles (highest-priority slices first).

        Returns (batches, function ids left out because of max_batches).
        """
        groups: list[list[CodeSlice]] = []
        used = 0
        for sl in self.slices:
            if not groups or used + sl.chars > max_chars:
                groups.append([])
                used = 0
            groups[-1].append(sl)
            used += sl.chars
        left_out = [sl.function_id for g in groups[max_batches:] for sl in g]
        out = [
            SliceBundle(
                slices=g, structure_summary=self.structure_summary, codebase_chars=self.codebase_chars,
                slice_chars=sum(sl.chars for sl in g), summary_chars=self.summary_chars,
            )
            for g in groups[:max_batches]
        ]
        return out, left_out

    @property
    def pct_codebase_sent(self) -> float:
        return round(100 * self.slice_chars / self.codebase_chars, 2) if self.codebase_chars else 0.0

    def stats(self) -> dict:
        return {
            "codebase_chars": self.codebase_chars,
            "slice_chars": self.slice_chars,
            "summary_chars": self.summary_chars,
            "slices": len(self.slices),
            "omitted_candidates": len(self.omitted_candidates),
            "pct_codebase_text_sent": self.pct_codebase_sent,
        }


class SliceCollector:
    def __init__(self, max_slice_chars: int = 6_000, max_total_chars: int | None = None, max_summary_chars: int = 12_000) -> None:
        self.max_slice_chars = max_slice_chars
        self.max_total_chars = max_total_chars   # None: keep every candidate; requests are batched later
        self.max_summary_chars = max_summary_chars

    def extract(self, candidate: Assessment, source: str) -> CodeSlice:
        """Lines lineno..end_lineno (decorators + signature + body) of one function."""
        lines = source.splitlines()
        code = "\n".join(lines[candidate.lineno - 1 : candidate.end_lineno])
        truncated = False
        if len(code) > self.max_slice_chars:
            kept = code[: self.max_slice_chars]
            kept = kept[: kept.rfind("\n")] if "\n" in kept else kept
            remaining = code[len(kept):].count("\n") + 1
            mark = "#" if candidate.language == "python" else "//"
            code = f"{kept}\n    {mark} ... [AgentBridge: truncated, {remaining} more lines]"
            truncated = True
        return CodeSlice(
            function_id=candidate.function_id, file=candidate.file, lineno=candidate.lineno,
            end_lineno=candidate.end_lineno, signature=candidate.signature, code=code,
            chars=len(code), truncated=truncated, language=candidate.language,
        )

    def structure_summary(self, modules: list[ModuleInfo]) -> str:
        """One line per module: classes, function names and internal/external imports - no code."""
        out: list[str] = []
        used = 0
        for m in sorted(modules, key=lambda x: x.file):
            top_fns = [f.name for f in m.functions if f.class_name is None and "<locals>" not in f.qualname]
            classes = [f"{c.name}({len(c.methods)} methods)" for c in m.classes]
            imports = sorted({i.top_level for i in m.imports if i.top_level})
            line = f"{m.file}: classes=[{', '.join(classes)}] functions=[{', '.join(top_fns[:15])}"
            line += f"{', ...' if len(top_fns) > 15 else ''}] imports=[{', '.join(imports[:12])}]"
            if used + len(line) + 1 > self.max_summary_chars:
                out.append(f"... ({len(modules) - len(out)} more modules omitted)")
                break
            out.append(line)
            used += len(line) + 1
        return "\n".join(out)

    def collect(self, candidates: list[Assessment], sources: dict[str, str], modules: list[ModuleInfo]) -> SliceBundle:
        bundle = SliceBundle(codebase_chars=sum(len(s) for s in sources.values()))
        ordered = sorted((c for c in candidates if c.verdict == "candidate"), key=lambda c: (-c.score, -c.complexity))
        for cand in ordered:
            src = sources.get(cand.file)
            if src is None:
                logger.warning("No source for %s; skipping slice", cand.file)
                continue
            sl = self.extract(cand, src)
            if self.max_total_chars is not None and bundle.slice_chars + sl.chars > self.max_total_chars:
                bundle.omitted_candidates.append(cand.function_id)
                continue
            bundle.slices.append(sl)
            bundle.slice_chars += sl.chars
        bundle.structure_summary = self.structure_summary(modules)
        bundle.summary_chars = len(bundle.structure_summary)
        return bundle
