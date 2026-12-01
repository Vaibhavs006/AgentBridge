"use client";

import Link from "next/link";
import { use, useEffect, useState } from "react";

import { Badge, Card, ErrorBox, Stat, frameworkTone, riskTone } from "@/components/ui";
import { api, type Playbook, type PlaybookEntry } from "@/lib/api";

function Entry({ e, index }: { e: PlaybookEntry; index: number }) {
  return (
    <li className={`rounded-md border p-4 ${e.recommended ? "border-zinc-200 dark:border-zinc-800" : "border-dashed border-zinc-300 opacity-75 dark:border-zinc-700"}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-zinc-500">#{index + 1}</span>
        <span className="font-mono text-sm font-semibold">{e.qualname}</span>
        <span className="font-mono text-xs text-zinc-500">
          {e.file}:{e.lineno}
        </span>
        <span className="ml-auto flex flex-wrap gap-1.5">
          {e.recommended ? (
            <Badge tone={frameworkTone(e.framework)}>{e.framework}</Badge>
          ) : (
            <Badge tone="neutral">not recommended</Badge>
          )}
          <Badge tone={riskTone(e.risk_level)}>{e.risk_level} risk</Badge>
          <Badge>{e.integration_pattern}</Badge>
          <Badge tone={e.framework_source === "llm" ? "blue" : "neutral"}>source: {e.framework_source}</Badge>
          {e.confidence !== null && <Badge>LLM confidence {e.confidence.toFixed(2)}</Badge>}
        </span>
      </div>
      <p className="mt-1 font-mono text-xs text-zinc-500">{e.signature}</p>

      <p className="mt-3 text-sm">
        <span className="font-medium">Agent role:</span> {e.agent_role}
      </p>
      {e.rationale && (
        <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
          <span className="font-medium text-zinc-800 dark:text-zinc-200">Rationale:</span> {e.rationale}
        </p>
      )}
      {e.llm_agrees_with_heuristic === false && (
        <p className="mt-1 text-xs text-amber-700 dark:text-amber-400">
          The LLM chose a different framework than the heuristics ({e.heuristic_framework}).
        </p>
      )}

      <h4 className="mt-3 text-sm font-medium">Refactoring steps (original code untouched)</h4>
      <ol className="mt-1 list-decimal space-y-1 pl-5 text-sm">
        {e.refactoring_steps.map((s, i) => (
          <li key={i}>{s}</li>
        ))}
      </ol>

      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-zinc-600 dark:text-zinc-400">Evidence and risks</summary>
        <ul className="mt-2 space-y-1">
          {e.heuristic_signals.map((s) => (
            <li key={s.kind} className="text-xs">
              <span className="font-mono text-zinc-500">+{s.weight} {s.kind}</span> — {s.detail}
            </li>
          ))}
        </ul>
        <ul className="mt-2 list-disc pl-5 text-xs text-zinc-600 dark:text-zinc-400">
          {e.risks.map((r, i) => (
            <li key={i}>{r}</li>
          ))}
        </ul>
        <p className="mt-2 text-xs text-zinc-500">Heuristic score {e.heuristic_score} · CC {e.complexity} · code slice {e.slice_sent_to_llm ? "included in the prompt" : "not included"}</p>
      </details>
    </li>
  );
}

export default function PlaybookView({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [pb, setPb] = useState<Playbook | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.playbook(id).then(setPb).catch((e: Error) => setError(e.message));
  }, [id]);

  if (error)
    return (
      <div className="space-y-3">
        <ErrorBox message={error} />
        <Link href={`/reports/${id}`} className="text-sm underline">
          ← Back to report
        </Link>
      </div>
    );
  if (!pb) return <p className="text-sm text-zinc-500">Loading playbook…</p>;

  const u = pb.llm_usage;
  const recommended = pb.entries.filter((e) => e.recommended);

  return (
    <div className="space-y-6">
      <div>
        <Link href={`/reports/${id}`} className="text-xs text-zinc-500 underline">
          ← Report {id}
        </Link>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight">Modernization Playbook</h1>
        <p className="font-mono text-sm text-zinc-500">{pb.source}</p>
      </div>

      {pb.mode === "heuristics-only" ? (
        <div className="rounded-lg border border-amber-300 bg-amber-50 p-4 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-200">
          <strong>Heuristics-only playbook.</strong> {pb.fallback_reason}. Frameworks and steps below come from rule-based
          signals and templates, not from an LLM review of the code.
        </div>
      ) : (
        <div className="rounded-lg border border-sky-200 bg-sky-50 p-4 text-sm text-sky-900 dark:border-sky-900 dark:bg-sky-950 dark:text-sky-200">
          Generated with <strong>{pb.model}</strong> from function slices, merged with heuristic signals.
        </div>
      )}

      <Card title="Summary">
        <p className="text-sm">{pb.summary}</p>
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-zinc-600 dark:text-zinc-400">
          {pb.guardrails.map((g) => (
            <li key={g}>{g}</li>
          ))}
        </ul>
      </Card>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label="Recommended" value={recommended.length} hint={`of ${pb.entries.length} candidates`} />
        <Stat
          label="Frameworks"
          value={
            <span className="flex flex-wrap gap-1 text-sm font-normal">
              {Object.entries(pb.framework_counts).map(([k, v]) => (
                <Badge key={k} tone={frameworkTone(k)}>
                  {k} {v}
                </Badge>
              ))}
              {Object.keys(pb.framework_counts).length === 0 && "—"}
            </span>
          }
        />
        <Stat label="Code text sent to LLM" value={`${u.pct_codebase_text_sent ?? 0}%`} hint={`${Number(u.slice_chars ?? 0).toLocaleString()} chars in ${u.slices ?? 0} slices`} />
        <Stat
          label="LLM call"
          value={u.llm_called ? `${u.latency_s ?? "?"} s` : "not called"}
          hint={u.prompt_chars ? `${Number(u.prompt_chars).toLocaleString()} prompt chars` : u.prompt_chars_if_sent ? `prompt would be ${Number(u.prompt_chars_if_sent).toLocaleString()} chars` : undefined}
        />
      </div>

      <Card title="Recommendations">
        <ul className="space-y-3">
          {pb.entries.map((e, i) => (
            <Entry key={e.function_id} e={e} index={i} />
          ))}
        </ul>
      </Card>
    </div>
  );
}
