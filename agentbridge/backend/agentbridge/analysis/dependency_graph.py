"""Directed import graph between the repository's own modules (networkx)."""

import logging
import statistics

import networkx as nx
from pydantic import BaseModel, Field

from agentbridge.analysis.models import ModuleInfo

logger = logging.getLogger(__name__)


class ModuleMetrics(BaseModel):
    module: str
    file: str
    fan_in: int          # internal modules importing this one
    fan_out: int         # internal modules this one imports
    instability: float   # fan_out / (fan_in + fan_out); 0 = stable, 1 = unstable
    external_imports: list[str] = Field(default_factory=list)
    in_cycle: bool = False
    highly_coupled: bool = False


class GraphSummary(BaseModel):
    nodes: list[dict] = Field(default_factory=list)   # {id, module, file, fan_in, fan_out, in_cycle, highly_coupled}
    edges: list[dict] = Field(default_factory=list)   # {source, target}
    cycles: list[list[str]] = Field(default_factory=list)          # sample of simple cycles (module names)
    cyclic_components: list[list[str]] = Field(default_factory=list)  # SCCs with >1 module
    coupled_threshold: float = 0.0
    metrics: list[ModuleMetrics] = Field(default_factory=list)


class DependencyGraph:
    """Build the internal import graph and flag circular / highly coupled modules."""

    def __init__(self, max_cycles: int = 50, max_cycle_length: int = 8, min_coupling: int = 8) -> None:
        self.max_cycles = max_cycles
        self.max_cycle_length = max_cycle_length
        self.min_coupling = min_coupling   # absolute floor so tiny repos don't flag everything
        self.graph: nx.DiGraph = nx.DiGraph()

    @staticmethod
    def _resolve(target: str, known: dict[str, str]) -> str | None:
        """Map an imported dotted name to the longest matching internal module, if any."""
        parts = target.split(".")
        for i in range(len(parts), 0, -1):
            hit = known.get(".".join(parts[:i]))
            if hit:
                return hit
        return None

    def build(self, modules: list[ModuleInfo]) -> GraphSummary:
        g = nx.DiGraph()
        by_language: dict[str, dict[str, str]] = {}   # python / jvm / js modules never import each other
        family = {"javascript": "js", "typescript": "js", "java": "jvm", "kotlin": "jvm", "scala": "jvm"}
        for m in modules:
            g.add_node(m.file, module=m.module)
            known = by_language.setdefault(family.get(m.language, m.language), {})
            if m.module in known and known[m.module] != m.file:
                logger.debug("Module name collision %s: %s vs %s", m.module, known[m.module], m.file)
                continue
            known[m.module] = m.file

        external: dict[str, set[str]] = {m.file: set() for m in modules}
        for m in modules:
            lang = family.get(m.language, m.language)
            known = by_language[lang]
            for imp in m.imports:
                if lang == "js" and imp.level == 0:   # bare specifiers are npm packages, not repo files
                    external[m.file].add(imp.module)
                    continue
                # `from pkg import sub` may import a submodule; try those first.
                # Longest-prefix matching means `from pkg import func` resolves to pkg/__init__.py.
                name_targets = [f"{imp.module}.{n}" if imp.module else n for n in imp.names if n != "*"]
                hits = {r for t in name_targets if (r := self._resolve(t, known))}
                if not hits and imp.module and (r := self._resolve(imp.module, known)):
                    hits = {r}
                for r in hits - {m.file}:
                    g.add_edge(m.file, r)
                if not hits and imp.module and imp.level == 0:
                    external[m.file].add(imp.top_level)
        self.graph = g
        return self._summarise(modules, external)

    def _summarise(self, modules: list[ModuleInfo], external: dict[str, set[str]]) -> GraphSummary:
        g = self.graph
        sccs = [sorted(c) for c in nx.strongly_connected_components(g) if len(c) > 1]
        in_cycle = {n for c in sccs for n in c}

        cycles: list[list[str]] = []
        if sccs:
            try:
                for cyc in nx.simple_cycles(g, length_bound=self.max_cycle_length):
                    cycles.append([g.nodes[n]["module"] for n in cyc])
                    if len(cycles) >= self.max_cycles:
                        break
            except Exception:
                logger.exception("Cycle enumeration failed; reporting strongly connected components only")

        degrees = [g.in_degree(n) + g.out_degree(n) for n in g.nodes]
        if len(degrees) >= 2:
            threshold = statistics.mean(degrees) + 2 * statistics.pstdev(degrees)
        else:
            threshold = float("inf")
        threshold = max(threshold, float(self.min_coupling))

        metrics: list[ModuleMetrics] = []
        nodes: list[dict] = []
        for m in modules:
            fi, fo = g.in_degree(m.file), g.out_degree(m.file)
            coupled = (fi + fo) >= threshold
            mm = ModuleMetrics(
                module=m.module, file=m.file, fan_in=fi, fan_out=fo,
                instability=round(fo / (fi + fo), 3) if (fi + fo) else 0.0,
                external_imports=sorted(external.get(m.file, set())),
                in_cycle=m.file in in_cycle, highly_coupled=coupled,
            )
            metrics.append(mm)
            nodes.append({
                "id": m.file, "module": m.module, "fan_in": fi, "fan_out": fo,
                "in_cycle": mm.in_cycle, "highly_coupled": coupled,
            })
        return GraphSummary(
            nodes=nodes,
            edges=[{"source": s, "target": t} for s, t in g.edges],
            cycles=cycles,
            cyclic_components=[[g.nodes[n]["module"] for n in c] for c in sccs],
            coupled_threshold=round(threshold, 2),
            metrics=metrics,
        )
