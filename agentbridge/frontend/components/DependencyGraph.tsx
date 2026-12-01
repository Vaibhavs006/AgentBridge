"use client";

import { useMemo, useState } from "react";

import type { GraphNode } from "@/lib/api";

type Props = {
  nodes: GraphNode[];
  edges: { source: string; target: string }[];
  maxNodes?: number;
};

type Pos = { x: number; y: number };

const W = 900;
const H = 560;

/** Deterministic force-directed layout (no external dependency). */
function layout(nodes: GraphNode[], edges: { source: string; target: string }[]): Map<string, Pos> {
  const n = nodes.length;
  const pos = nodes.map((_, i) => {
    const a = (2 * Math.PI * i) / Math.max(n, 1);
    return { x: W / 2 + (W / 3) * Math.cos(a), y: H / 2 + (H / 3) * Math.sin(a) };
  });
  const index = new Map(nodes.map((nd, i) => [nd.id, i]));
  const links = edges
    .map((e) => [index.get(e.source), index.get(e.target)] as const)
    .filter((l): l is readonly [number, number] => l[0] !== undefined && l[1] !== undefined);
  const k = Math.sqrt((W * H) / Math.max(n, 1)) * 0.6;
  let temp = W / 8;
  for (let iter = 0; iter < 250; iter++) {
    const disp = pos.map(() => ({ x: 0, y: 0 }));
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        const dx = pos[i].x - pos[j].x;
        const dy = pos[i].y - pos[j].y;
        const d2 = Math.max(dx * dx + dy * dy, 0.01);
        const f = (k * k) / d2;
        disp[i].x += dx * f; disp[i].y += dy * f;
        disp[j].x -= dx * f; disp[j].y -= dy * f;
      }
    }
    for (const [a, b] of links) {
      const dx = pos[a].x - pos[b].x;
      const dy = pos[a].y - pos[b].y;
      const d = Math.max(Math.sqrt(dx * dx + dy * dy), 0.01);
      const f = d / k;
      disp[a].x -= dx * f; disp[a].y -= dy * f;
      disp[b].x += dx * f; disp[b].y += dy * f;
    }
    for (let i = 0; i < n; i++) {
      disp[i].x += (W / 2 - pos[i].x) * 0.02;
      disp[i].y += (H / 2 - pos[i].y) * 0.02;
      const d = Math.max(Math.hypot(disp[i].x, disp[i].y), 0.01);
      pos[i].x = Math.min(W - 20, Math.max(20, pos[i].x + (disp[i].x / d) * Math.min(d, temp)));
      pos[i].y = Math.min(H - 20, Math.max(20, pos[i].y + (disp[i].y / d) * Math.min(d, temp)));
    }
    temp *= 0.98;
  }
  return new Map(nodes.map((nd, i) => [nd.id, pos[i]]));
}

export function DependencyGraph({ nodes, edges, maxNodes = 120 }: Props) {
  const [selected, setSelected] = useState<string | null>(null);

  const { shown, shownEdges, positions, truncated } = useMemo(() => {
    const ranked = [...nodes].sort(
      (a, b) => Number(b.in_cycle) - Number(a.in_cycle) || b.fan_in + b.fan_out - (a.fan_in + a.fan_out),
    );
    // Hide isolated modules when the graph is big; they carry no dependency information.
    const connected = nodes.length > 40 ? ranked.filter((n) => n.fan_in + n.fan_out > 0) : ranked;
    const shown = connected.slice(0, maxNodes);
    const ids = new Set(shown.map((n) => n.id));
    const shownEdges = edges.filter((e) => ids.has(e.source) && ids.has(e.target));
    return { shown, shownEdges, positions: layout(shown, shownEdges), truncated: nodes.length - shown.length };
  }, [nodes, edges, maxNodes]);

  if (nodes.length === 0) return <p className="text-sm text-zinc-500">No Python modules found.</p>;

  const neighbours = new Set<string>();
  if (selected) {
    for (const e of shownEdges) {
      if (e.source === selected) neighbours.add(e.target);
      if (e.target === selected) neighbours.add(e.source);
    }
  }
  const sel = shown.find((n) => n.id === selected);

  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full rounded-md bg-zinc-50 dark:bg-zinc-950" role="img" aria-label="Module import graph">
        <defs>
          <marker id="arrow" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
            <path d="M 0 0 L 10 5 L 0 10 z" className="fill-zinc-400" />
          </marker>
        </defs>
        {shownEdges.map((e, i) => {
          const a = positions.get(e.source)!;
          const b = positions.get(e.target)!;
          const active = selected && (e.source === selected || e.target === selected);
          return (
            <line
              key={i}
              x1={a.x} y1={a.y} x2={b.x} y2={b.y}
              markerEnd="url(#arrow)"
              className={active ? "stroke-sky-500" : "stroke-zinc-300 dark:stroke-zinc-700"}
              strokeWidth={active ? 1.6 : 0.8}
              opacity={selected && !active ? 0.25 : 1}
            />
          );
        })}
        {shown.map((n) => {
          const p = positions.get(n.id)!;
          const r = 4 + Math.min(10, Math.sqrt(n.fan_in) * 2);
          const fill = n.in_cycle ? "fill-red-500" : n.highly_coupled ? "fill-amber-500" : "fill-zinc-500";
          const dim = selected && n.id !== selected && !neighbours.has(n.id);
          const label = shown.length <= 40 || n.fan_in + n.fan_out >= 6 || n.id === selected;
          return (
            <g key={n.id} onClick={() => setSelected(n.id === selected ? null : n.id)} className="cursor-pointer" opacity={dim ? 0.3 : 1}>
              <circle cx={p.x} cy={p.y} r={r} className={`${fill} stroke-white dark:stroke-zinc-950`} strokeWidth={1.5}>
                <title>{`${n.module} (${n.id})\nfan-in ${n.fan_in}, fan-out ${n.fan_out}`}</title>
              </circle>
              {label && (
                <text x={p.x + r + 2} y={p.y + 3} className="fill-zinc-700 text-[10px] dark:fill-zinc-300">
                  {n.module.split(".").slice(-2).join(".")}
                </text>
              )}
            </g>
          );
        })}
      </svg>
      <div className="mt-2 flex flex-wrap items-center gap-4 text-xs text-zinc-500">
        <span className="flex items-center gap-1"><span className="inline-block h-2.5 w-2.5 rounded-full bg-red-500" /> in a circular import</span>
        <span className="flex items-center gap-1"><span className="inline-block h-2.5 w-2.5 rounded-full bg-amber-500" /> highly coupled</span>
        <span className="flex items-center gap-1"><span className="inline-block h-2.5 w-2.5 rounded-full bg-zinc-500" /> other</span>
        <span>node size = fan-in · arrow = &quot;imports&quot; · click a node to highlight</span>
        {truncated > 0 && <span>{truncated} isolated or low-degree modules hidden</span>}
      </div>
      {sel && (
        <p className="mt-2 text-sm">
          <span className="font-mono">{sel.module}</span> — imported by {sel.fan_in}, imports {sel.fan_out}
          {sel.in_cycle && " · part of a cycle"}
          {sel.highly_coupled && " · highly coupled"}
        </p>
      )}
    </div>
  );
}
