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
        disp[i].x += dx * f;
        disp[i].y += dy * f;
        disp[j].x -= dx * f;
        disp[j].y -= dy * f;
      }
    }
    for (const [a, b] of links) {
      const dx = pos[a].x - pos[b].x;
      const dy = pos[a].y - pos[b].y;
      const d = Math.max(Math.sqrt(dx * dx + dy * dy), 0.01);
      const f = d / k;
      disp[a].x -= dx * f;
      disp[a].y -= dy * f;
      disp[b].x += dx * f;
      disp[b].y += dy * f;
    }
    for (let i = 0; i < n; i++) {
      disp[i].x += (W / 2 - pos[i].x) * 0.25;
      disp[i].y += (H / 2 - pos[i].y) * 0.4;
      const d = Math.max(Math.hypot(disp[i].x, disp[i].y), 0.01);
      pos[i].x = Math.min(W - 20, Math.max(20, pos[i].x + (disp[i].x / d) * Math.min(d, temp)));
      pos[i].y = Math.min(H - 20, Math.max(20, pos[i].y + (disp[i].y / d) * Math.min(d, temp)));
    }
    temp *= 0.98;
  }
  return new Map(nodes.map((nd, i) => [nd.id, pos[i]]));
}

export function DependencyGraph({ nodes, edges, maxNodes = 45 }: Props) {
  const [selected, setSelected] = useState<string | null>(null);

  const { shown, shownEdges, positions, truncated } = useMemo(() => {
    // Draw only the most connected files that link to each other; loose groups would just fill the corners.
    const top = [...nodes].sort((a, b) => b.fan_in + b.fan_out - (a.fan_in + a.fan_out)).slice(0, maxNodes);
    const ids = new Set(top.map((n) => n.id));
    const links = edges.filter((e) => ids.has(e.source) && ids.has(e.target));
    const near = new Map<string, string[]>();
    for (const e of links) {
      near.set(e.source, [...(near.get(e.source) ?? []), e.target]);
      near.set(e.target, [...(near.get(e.target) ?? []), e.source]);
    }
    let largest = new Set<string>();
    const seen = new Set<string>();
    for (const n of top) {
      if (seen.has(n.id)) continue;
      const group = new Set([n.id]);
      for (const x of group) for (const y of near.get(x) ?? []) group.add(y);
      group.forEach((x) => seen.add(x));
      if (group.size > largest.size) largest = group;
    }
    const shown = top.filter((n) => largest.has(n.id));
    const shownEdges = links.filter((e) => largest.has(e.source));
    return { shown, shownEdges, positions: layout(shown, shownEdges), truncated: nodes.length - shown.length };
  }, [nodes, edges, maxNodes]);

  // Labels go to the most used files first and are skipped where they would overlap another one.
  const labelled = useMemo(() => {
    const boxes: { x: number; y: number; w: number }[] = [];
    const out = new Map<string, string>();
    for (const n of [...shown].sort((a, b) => b.fan_in - a.fan_in)) {
      const p = positions.get(n.id)!;
      const name = (n.id.split("/").pop() ?? n.module).slice(0, 26);
      const w = name.length * 6.2 + 16;
      if (p.x + w > W || boxes.some((o) => Math.abs(o.y - p.y) < 13 && p.x < o.x + o.w && o.x < p.x + w)) continue;
      boxes.push({ x: p.x, y: p.y, w });
      out.set(n.id, name);
    }
    return out;
  }, [shown, positions]);

  if (nodes.length === 0) return <p className="text-sm text-muted">No connected files found.</p>;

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
      <div className="overflow-x-auto">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="h-auto w-full min-w-[640px] rounded-lg bg-sunken"
          role="img"
          aria-label="Module import graph"
        >
          <defs>
            <marker id="arrow" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
              <path d="M 0 0 L 10 5 L 0 10 z" className="fill-muted" />
            </marker>
          </defs>
          {shownEdges.map((e, i) => {
            const a = positions.get(e.source)!;
            const b = positions.get(e.target)!;
            const active = selected && (e.source === selected || e.target === selected);
            return (
              <line
                key={i}
                x1={a.x}
                y1={a.y}
                x2={b.x}
                y2={b.y}
                markerEnd="url(#arrow)"
                className={active ? "stroke-accent" : "stroke-line"}
                strokeWidth={active ? 1.6 : 0.8}
                opacity={selected && !active ? 0.25 : 1}
              />
            );
          })}
          {shown.map((n) => {
            const p = positions.get(n.id)!;
            const r = 4 + Math.min(10, Math.sqrt(n.fan_in) * 2);
            const fill = n.in_cycle ? "fill-bad" : n.highly_coupled ? "fill-warn" : "fill-muted";
            const dim = selected && n.id !== selected && !neighbours.has(n.id);
            const label = labelled.get(n.id) ?? (n.id === selected ? n.id.split("/").pop() : null);
            return (
              <g key={n.id} onClick={() => setSelected(n.id === selected ? null : n.id)} className="cursor-pointer" opacity={dim ? 0.3 : 1}>
                <circle cx={p.x} cy={p.y} r={r} className={`${fill} stroke-surface`} strokeWidth={1.5}>
                  <title>{`${n.module} (${n.id})\nfan-in ${n.fan_in}, fan-out ${n.fan_out}`}</title>
                </circle>
                {label && (
                  <text x={p.x + r + 2} y={p.y + 3} className="fill-ink text-[11px]">
                    {label}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-4 text-xs text-muted">
        <span className="flex items-center gap-1">
          <span className="inline-block h-2.5 w-2.5 rounded-full bg-bad" /> part of an import loop
        </span>
        <span className="flex items-center gap-1">
          <span className="inline-block h-2.5 w-2.5 rounded-full bg-warn" /> connected to many files
        </span>
        <span className="flex items-center gap-1">
          <span className="inline-block h-2.5 w-2.5 rounded-full bg-muted" /> other
        </span>
        <span>Bigger dots are used by more files. Click a dot to see its connections.</span>
        {truncated > 0 && (
          <span>
            Showing the {shown.length} most connected files; {truncated.toLocaleString()} others are hidden.
          </span>
        )}
      </div>
      {sel && (
        <p className="mt-2 text-sm">
          <span className="font-mono text-xs break-all">{sel.id}</span> is used by {sel.fan_in} and uses {sel.fan_out} other files
          {sel.in_cycle && " · part of an import loop"}
          {sel.highly_coupled && " · connected to many files"}
        </p>
      )}
    </div>
  );
}
