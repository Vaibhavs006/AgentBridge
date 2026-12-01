"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { use, useEffect, useMemo, useState } from "react";

import { DependencyGraph } from "@/components/DependencyGraph";
import { Badge, Card, ErrorBox, Stat, frameworkTone, riskTone } from "@/components/ui";
import { api, type Assessment, type Report } from "@/lib/api";

function CandidateCard({ c }: { c: Assessment }) {
  return (
    <li className="rounded-md border border-zinc-200 p-4 dark:border-zinc-800">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-sm font-semibold">{c.qualname}</span>
        <span className="font-mono text-xs text-zinc-500">
          {c.file}:{c.lineno}
        </span>
        <span className="ml-auto flex flex-wrap gap-1.5">
          <Badge>score {c.score}</Badge>
          <Badge>CC {c.complexity}</Badge>
          <Badge tone={riskTone(c.risk_level)}>{c.risk_level} risk</Badge>
          {c.suggested_framework && <Badge tone={frameworkTone(c.suggested_framework)}>{c.suggested_framework}</Badge>}
        </span>
      </div>
      <ul className="mt-3 space-y-1 text-sm">
        {c.signals.map((s) => (
          <li key={s.kind} className="flex gap-2">
            <span className="w-8 shrink-0 text-right font-mono text-xs text-zinc-500">+{s.weight}</span>
            <span>
              <span className="font-mono text-xs text-zinc-500">{s.kind}</span> — {s.detail}
            </span>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-sm text-zinc-600 dark:text-zinc-400">
        <span className="font-medium text-zinc-800 dark:text-zinc-200">Risk:</span> {c.risk_reasons.join("; ")}
      </p>
      {c.framework_reason && (
        <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
          <span className="font-medium text-zinc-800 dark:text-zinc-200">Why {c.suggested_framework}:</span> {c.framework_reason}
        </p>
      )}
    </li>
  );
}

export default function ReportView({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState("");
  const [showAll, setShowAll] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [hasPlaybook, setHasPlaybook] = useState(false);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    const load = async () => {
      try {
        const r = await api.report(id);
        if (cancelled) return;
        setReport(r);
        if (r.status === "running") timer = setTimeout(load, 1500);
      } catch (e) {
        if (!cancelled) setError((e as Error).message);
      }
    };
    load();
    api.playbook(id).then(() => !cancelled && setHasPlaybook(true)).catch(() => undefined);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [id]);

  const threshold = Number(report?.settings?.complexity_threshold ?? 20);
  const functions = useMemo(() => {
    const all = report?.functions ?? [];
    const q = filter.trim().toLowerCase();
    return q ? all.filter((f) => f.qualname.toLowerCase().includes(q) || f.file.toLowerCase().includes(q)) : all;
  }, [report, filter]);

  async function generate() {
    setGenerating(true);
    setError(null);
    try {
      await api.createPlaybook(id);
      router.push(`/reports/${id}/playbook`);
    } catch (e) {
      setError((e as Error).message);
      setGenerating(false);
    }
  }

  if (error && !report) return <ErrorBox message={error} />;
  if (!report) return <p className="text-sm text-zinc-500">Loading report…</p>;

  const s = report.stats ?? {};
  const num = (k: string) => (typeof s[k] === "number" ? (s[k] as number) : 0);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="text-xs text-zinc-500">Report {report.id}</p>
          <h1 className="truncate font-mono text-lg font-semibold">{report.source}</h1>
          <p className="text-xs text-zinc-500">
            {report.source_kind}
            {report.commit && <> · commit {report.commit.slice(0, 10)}</>}
            {report.completed_at && <> · {new Date(report.completed_at).toLocaleString()}</>}
          </p>
        </div>
        {report.status === "completed" && (
          <div className="flex gap-2">
            {hasPlaybook && (
              <Link href={`/reports/${id}/playbook`} className="rounded-md border border-zinc-300 px-3 py-2 text-sm dark:border-zinc-700">
                View playbook
              </Link>
            )}
            <button
              onClick={generate}
              disabled={generating || num("candidates") === 0}
              className="rounded-md bg-zinc-900 px-3 py-2 text-sm font-medium text-white disabled:opacity-40 dark:bg-zinc-100 dark:text-zinc-900"
            >
              {generating ? "Generating playbook…" : hasPlaybook ? "Regenerate playbook" : "Generate playbook"}
            </button>
          </div>
        )}
      </div>

      {error && <ErrorBox message={error} />}
      {report.status === "running" && (
        <Card>
          <p className="text-sm">Analysis running… (cloning, parsing and scoring). This page refreshes automatically.</p>
        </Card>
      )}
      {report.status === "failed" && <ErrorBox message={`Analysis failed: ${report.error}`} />}

      {report.status === "completed" && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Stat label="Python files" value={num("python_files")} hint={`${num("source_files")} source files total`} />
            <Stat label="Functions" value={num("functions").toLocaleString()} hint={`${num("classes")} classes`} />
            <Stat label="Python LOC" value={num("python_loc").toLocaleString()} />
            <Stat label="Candidates" value={num("candidates")} hint={`${num("rejected_with_signals")} rejected with signals`} />
            <Stat label="Parse errors" value={num("parse_errors")} hint="e.g. Python 2 files" />
            <Stat label="Circular import groups" value={num("cyclic_components")} />
            <Stat label="Analysis time" value={`${report.timings?.total_s?.toFixed(1) ?? "?"} s`} hint={`incl. ${report.timings?.resolve_s?.toFixed(1) ?? 0}s fetch`} />
            <Stat
              label="Code text for LLM"
              value={`${report.llm_budget?.pct_codebase_text_sent ?? 0}%`}
              hint={`${(report.llm_budget?.slice_chars ?? 0).toLocaleString()} of ${(report.llm_budget?.codebase_chars ?? 0).toLocaleString()} chars`}
            />
          </div>
          {report.source_unchanged && (
            <p className="text-xs text-zinc-500">✓ Source files were verified unchanged (size + mtime) before and after analysis.</p>
          )}

          <Card title={`Agent candidates (${report.candidates?.length ?? 0})`}>
            {report.candidates?.length ? (
              <ul className="space-y-3">
                {report.candidates.map((c) => (
                  <CandidateCard key={c.function_id} c={c} />
                ))}
              </ul>
            ) : (
              <p className="text-sm text-zinc-500">No function met the candidate threshold. See rejected functions below.</p>
            )}
          </Card>

          <Card
            title="Cyclomatic complexity per function"
            actions={
              <input
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
                placeholder="Filter by name or file"
                className="rounded-md border border-zinc-300 bg-white px-2 py-1 text-sm dark:border-zinc-700 dark:bg-zinc-950"
              />
            }
          >
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-xs text-zinc-500">
                  <tr>
                    <th className="py-1 pr-3 font-medium">Function</th>
                    <th className="py-1 pr-3 font-medium">File</th>
                    <th className="py-1 pr-3 text-right font-medium">CC</th>
                    <th className="py-1 pr-3 font-medium">Rank</th>
                    <th className="py-1 text-right font-medium">Lines</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
                  {(showAll ? functions : functions.slice(0, 25)).map((f) => (
                    <tr key={f.id}>
                      <td className="py-1 pr-3 font-mono text-xs">{f.qualname}</td>
                      <td className="py-1 pr-3 font-mono text-xs text-zinc-500">
                        {f.file}:{f.lineno}
                      </td>
                      <td className={`py-1 pr-3 text-right tabular-nums ${f.complexity >= threshold ? "font-semibold text-red-600 dark:text-red-400" : ""}`}>
                        {f.complexity}
                      </td>
                      <td className="py-1 pr-3">
                        <Badge tone={f.rank <= "B" ? "green" : f.rank <= "C" ? "amber" : "red"}>{f.rank}</Badge>
                      </td>
                      <td className="py-1 text-right tabular-nums text-zinc-500">{f.loc}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {functions.length > 25 && (
              <button onClick={() => setShowAll(!showAll)} className="mt-3 text-sm underline">
                {showAll ? "Show top 25" : `Show all ${functions.length.toLocaleString()}`}
              </button>
            )}
            <p className="mt-2 text-xs text-zinc-500">
              Highlighted values are at or above the threshold ({threshold}).
              {num("functions_listed") < num("functions") &&
                ` The report keeps the ${num("functions_listed").toLocaleString()} most complex of ${num("functions").toLocaleString()} functions.`}
            </p>
          </Card>

          <Card title="Internal dependency graph">
            {report.graph && <DependencyGraph nodes={report.graph.nodes} edges={report.graph.edges} />}
            {report.graph && report.graph.cyclic_components.length > 0 && (
              <div className="mt-4">
                <h3 className="text-sm font-medium">Circular import groups</h3>
                <ul className="mt-1 space-y-1 text-xs">
                  {report.graph.cyclic_components.slice(0, 10).map((c, i) => (
                    <li key={i} className="font-mono text-zinc-600 dark:text-zinc-400">
                      {c.join(" ↔ ")}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </Card>

          <Card title={`Rejected functions with signals (${num("rejected_with_signals")})`}>
            <details>
              <summary className="cursor-pointer text-sm text-zinc-600 dark:text-zinc-400">
                Show why these were not recommended
              </summary>
              <ul className="mt-3 divide-y divide-zinc-100 text-sm dark:divide-zinc-800">
                {(report.rejected ?? []).slice(0, 300).map((r) => (
                  <li key={r.function_id} className="py-2">
                    <span className="font-mono text-xs">{r.qualname}</span>{" "}
                    <span className="font-mono text-xs text-zinc-500">
                      {r.file}:{r.lineno}
                    </span>
                    <div className="text-xs text-zinc-600 dark:text-zinc-400">
                      {r.rejection_reason} · signals: {r.signals.map((s) => s.kind).join(", ")}
                    </div>
                  </li>
                ))}
              </ul>
            </details>
          </Card>

          {!!report.parse_errors?.length && (
            <Card title={`Files that could not be parsed (${report.parse_errors.length})`}>
              <ul className="space-y-1 font-mono text-xs">
                {report.parse_errors.slice(0, 50).map((p) => (
                  <li key={p.file}>
                    {p.file}: <span className="text-zinc-500">{p.error}</span>
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </>
      )}
    </div>
  );
}
