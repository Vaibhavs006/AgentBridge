"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { use, useEffect, useMemo, useState } from "react";

import { DependencyGraph } from "@/components/DependencyGraph";
import { Bridge } from "@/components/Bridge";
import { Lights } from "@/components/Lights";
import { ProjectHeader } from "@/components/ProjectHeader";
import { Body, Button, Scene, Notice, PageLoading, Panel, Risk, Spinner, buttonClass, inputClass } from "@/components/ui";
import { api, type Assessment, type Report } from "@/lib/api";
import { githubLink, mainSignal, plainRisk, plainSignal, plural, projectName } from "@/lib/text";

const PAGE = 10;

function Seconds() {
  const [n, setN] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setN((x) => x + 1), 1000);
    return () => clearInterval(t);
  }, []);
  return <span className="tabular-nums">{n}s</span>;
}

function Progress({ report }: { report: Report }) {
  const steps = [
    ["download", "Getting the project"],
    ["read", "Reading the code"],
    ["score", "Picking out the functions that matter"],
  ] as const;
  const at = Math.max(
    0,
    steps.findIndex(([k]) => k === report.stage),
  );
  return (
    <Scene
      scene={
        <Bridge lit={Array.from({ length: (at + 1) * 13 }, (_, i) => i)} className="block h-40 w-full sm:aspect-[1200/250] sm:h-auto" />
      }
    >
      <div className="grid min-h-[46vh] content-center gap-x-14 gap-y-10 py-12 lg:grid-cols-2">
        <div>
          <h1 className="text-4xl leading-[1.06] font-bold break-words sm:text-5xl">
            Reading {projectName(report.source).split("/").pop()}
          </h1>
          <p className="mt-4 max-w-md text-lg text-sky-muted">
            Small projects take a few seconds. Very large ones can take a minute or two.
          </p>
        </div>
        <ol className="space-y-6 self-center text-lg" aria-live="polite">
          {steps.map(([key, label], i) => (
            <li key={key} className={`flex items-center gap-4 ${i > at ? "text-sky-muted" : "font-semibold"}`}>
              <span
                aria-hidden="true"
                className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-base ${i < at ? "bg-signal text-signal-ink" : i === at ? "border border-signal text-signal" : "border border-sky-line"}`}
              >
                {i < at ? "✓" : i === at ? <Spinner /> : i + 1}
              </span>
              {label}
              {i < at && <span className="sr-only">, done</span>}
            </li>
          ))}
        </ol>
      </div>
    </Scene>
  );
}

function FunctionRow({ a, report }: { a: Assessment; report: Report }) {
  const link = githubLink(report.source, report.commit, a.file, a.lineno);
  const main = mainSignal(a.signals);
  return (
    <li>
      <details className="group">
        <summary className="flex list-none items-center gap-5 px-4 py-5 transition hover:bg-sunken/60 sm:px-6 [&::-webkit-details-marker]:hidden">
          <span className="min-w-0 flex-1">
            <span className="block font-mono text-[15px] font-semibold break-all">{a.qualname}</span>
            {main && <span className="mt-1.5 block text-[15px]">{plainSignal(main, a.complexity, a.io_libraries)}</span>}
            <span className="mt-1 block text-[13px] break-all text-muted">{a.file}</span>
            <span className="mt-2 block sm:hidden">
              <Risk level={a.risk_level} />
            </span>
          </span>
          <span className="hidden sm:block">
            <Risk level={a.risk_level} />
          </span>
          <span aria-hidden="true" className="text-xl text-muted transition group-open:rotate-90">
            ›
          </span>
        </summary>
        <div className="grid gap-6 px-4 pt-1 pb-6 text-[15px] sm:grid-cols-2 sm:px-6">
          <div>
            <h3 className="font-semibold">Why it was picked</h3>
            <ul className="mt-2 list-disc space-y-1 pl-5">
              {a.signals.map((s) => (
                <li key={s.kind}>{plainSignal(s, a.complexity, a.io_libraries)}</li>
              ))}
            </ul>
          </div>
          <div>
            <h3 className="font-semibold">Before you change it</h3>
            <ul className="mt-2 list-disc space-y-1 pl-5">
              {a.risk_reasons.map((r) => (
                <li key={r}>{plainRisk(r)}</li>
              ))}
            </ul>
          </div>
          <p className="text-muted sm:col-span-2">
            <span className="font-mono text-xs break-all">
              {a.file}, line {a.lineno}
            </span>
            {link && (
              <a href={link} target="_blank" rel="noreferrer" className="ml-3 font-semibold text-accent underline">
                Open on GitHub
              </a>
            )}
          </p>
        </div>
      </details>
    </li>
  );
}

export default function ReportView({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [planError, setPlanError] = useState<string | null>(null);
  const [making, setMaking] = useState(false);
  const [hasPlan, setHasPlan] = useState(false);
  const [query, setQuery] = useState("");
  const [risk, setRisk] = useState("");
  const [limit, setLimit] = useState(PAGE);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    const load = async () => {
      try {
        const r = await api.report(id);
        if (cancelled) return;
        setReport(r);
        if (r.status === "running") timer = setTimeout(load, 1000);
      } catch (e) {
        if (!cancelled) setError((e as Error).message);
      }
    };
    load();
    api
      .playbook(id)
      .then(() => !cancelled && setHasPlan(true))
      .catch(() => undefined);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [id]);

  const candidates = useMemo(() => report?.candidates ?? [], [report]);
  const matches = useMemo(() => {
    const q = query.trim().toLowerCase();
    return candidates.filter(
      (c) => (!risk || c.risk_level === risk) && (!q || c.qualname.toLowerCase().includes(q) || c.file.toLowerCase().includes(q)),
    );
  }, [candidates, query, risk]);

  async function retry() {
    if (!report) return;
    try {
      const next = await api.analyze(report.source);
      router.push(`/reports/${next.id}`);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function makePlan() {
    setMaking(true);
    setPlanError(null);
    try {
      await api.createPlaybook(id);
      router.push(`/reports/${id}/playbook`);
    } catch (e) {
      setPlanError((e as Error).message);
      setMaking(false);
    }
  }

  if (error)
    return (
      <Body>
        <Notice tone="bad" title="Can't open this project">
          {error}
        </Notice>
      </Body>
    );
  if (!report) return <PageLoading />;
  if (report.status === "running") return <Progress report={report} />;
  if (report.status === "failed")
    return (
      <Body className="space-y-5">
        <h1 className="max-w-2xl text-4xl leading-tight font-bold break-words">{projectName(report.source)} could not be analyzed</h1>
        <p>Check that the link is correct and the project is public, or that the folder still exists.</p>
        <Button onClick={retry}>Try again</Button>
        <details className="text-sm text-muted">
          <summary>Technical details</summary>
          <p className="mt-2 font-mono text-xs break-words">{report.error}</p>
        </details>
      </Body>
    );

  const s = report.stats ?? {};
  const num = (k: string) => (typeof s[k] === "number" ? (s[k] as number) : 0);
  const files = num("analysed_files") || num("python_files");
  const loops = report.graph?.cyclic_components ?? [];
  const nearMisses = (report.rejected ?? []).filter((r) => r.rejection_reason?.startsWith("signal score")).slice(0, 10);
  const worst = (report.functions ?? []).slice(0, 15);

  return (
    <>
      <ProjectHeader
        id={id}
        source={report.source}
        finished={report.completed_at}
        active="findings"
        hasPlan={hasPlan}
        headline={
          candidates.length
            ? `${plural(candidates.length, "function")} could be worth an AI agent`
            : "No function here looks like a good fit"
        }
        picture={
          <Lights
            total={num("functions")}
            lit={candidates.length}
            label={
              candidates.length
                ? `${candidates.length.toLocaleString()} of ${num("functions").toLocaleString()} are picked.`
                : `None of the ${num("functions").toLocaleString()} is picked.`
            }
          />
        }
      >
        <p className="mt-4 max-w-md text-lg text-sky-muted">
          {candidates.length
            ? hasPlan
              ? "Fixed rules picked these. The action plan shows which ones the AI agreed with."
              : "Fixed rules picked these. Next, an AI reads each one and decides which are really worth it."
            : "That's a fine result. Simple, exact code is better left alone."}
        </p>
        {candidates.length > 0 && hasPlan && (
          <Link href={`/reports/${id}/playbook`} className={`${buttonClass("signal")} mt-7`}>
            See the action plan
          </Link>
        )}
        {candidates.length > 0 && !hasPlan && (
          <div className="mt-7">
            <Button kind="signal" onClick={makePlan} disabled={making}>
              {making && <Spinner />}
              {making ? "The AI is reading your code" : "Make my action plan"}
            </Button>
            <p className="mt-3 text-sm text-sky-muted" aria-live="polite">
              {making ? (
                <>
                  Keep this page open. It can take a few minutes. <Seconds />
                </>
              ) : (
                `Sends ${report.llm_budget?.pct_codebase_text_sent ?? 0}% of the code to Google Gemini.`
              )}
            </p>
          </div>
        )}
        {planError && (
          <div className="mt-5">
            <Notice tone="bad" title="The plan could not be made">
              {planError}
            </Notice>
          </div>
        )}
      </ProjectHeader>
      <Body className="space-y-16">
        {candidates.length > 0 && (
          <section aria-labelledby="picked">
            <div className="flex flex-wrap items-end justify-between gap-4">
              <h2 id="picked" className="text-3xl font-bold">
                Functions to look at
              </h2>
              {candidates.length > PAGE && (
                <div className="flex w-full flex-col gap-3 sm:w-auto sm:flex-row">
                  <input
                    type="search"
                    aria-label="Search functions"
                    placeholder="Search by name or file"
                    value={query}
                    onChange={(e) => {
                      setQuery(e.target.value);
                      setLimit(PAGE);
                    }}
                    className={`${inputClass} sm:w-60`}
                  />
                  <select
                    aria-label="Filter by risk"
                    value={risk}
                    onChange={(e) => {
                      setRisk(e.target.value);
                      setLimit(PAGE);
                    }}
                    className={`${inputClass} shrink-0 pr-8 sm:w-auto!`}
                  >
                    <option value="">Any risk</option>
                    <option value="low">Safe to try</option>
                    <option value="medium">Some care needed</option>
                    <option value="high">Risky to change</option>
                  </select>
                </div>
              )}
            </div>
            <Panel className="mt-6 overflow-hidden">
              {matches.length ? (
                <ul className="divide-y divide-line">
                  {matches.slice(0, limit).map((c) => (
                    <FunctionRow key={c.function_id} a={c} report={report} />
                  ))}
                </ul>
              ) : (
                <p className="p-5 text-muted">No function matches. Try a shorter search or &quot;Any risk&quot;.</p>
              )}
            </Panel>
            {matches.length > limit && (
              <Button kind="quiet" className="mt-4" onClick={() => setLimit(limit + 20)}>
                Show {Math.min(20, matches.length - limit)} more of {matches.length - limit}
              </Button>
            )}
          </section>
        )}

        <section aria-labelledby="more">
          <h2 id="more" className="text-3xl font-bold">
            More about this project
          </h2>
          <Panel className="mt-6 divide-y divide-line">
            <details className="p-4 sm:p-6">
              <summary className="min-h-8 text-lg font-semibold">Most complex functions</summary>
              <p className="mt-2 text-sm text-muted">
                More paths through a function means more cases to understand and test. Above{" "}
                {Number(report.settings?.complexity_threshold ?? 20)} is hard to change safely.
              </p>
              <ul className="mt-4 space-y-3">
                {worst.map((f) => (
                  <li key={f.id} className="text-sm">
                    <div className="flex justify-between gap-4">
                      <span className="min-w-0 font-mono text-xs break-all" title={`${f.file}:${f.lineno}`}>
                        {f.qualname}
                      </span>
                      <span className="shrink-0 tabular-nums">{plural(f.complexity, "path")}</span>
                    </div>
                    <div className="mt-1.5 h-2 rounded-full bg-sunken" aria-hidden="true">
                      <div className="h-2 rounded-full bg-accent" style={{ width: `${(100 * f.complexity) / worst[0].complexity}%` }} />
                    </div>
                  </li>
                ))}
              </ul>
            </details>
            {report.graph && report.graph.edges.length > 0 && (
              <details className="p-4 sm:p-6">
                <summary className="min-h-8 text-lg font-semibold">How the files connect</summary>
                <div className="mt-4">
                  <DependencyGraph nodes={report.graph.nodes} edges={report.graph.edges} />
                </div>
                {loops.length > 0 && (
                  <p className="mt-4 text-sm">
                    {plural(loops.length, "group")} of files import each other in a loop, which makes them harder to change separately.
                  </p>
                )}
              </details>
            )}
            <details className="p-4 sm:p-6">
              <summary className="min-h-8 text-lg font-semibold">Scan details</summary>
              <dl className="mt-4 grid gap-x-8 gap-y-2 text-sm sm:grid-cols-2">
                {[
                  ["Files read", files.toLocaleString()],
                  ["Lines of code", (num("loc") || num("python_loc")).toLocaleString()],
                  ["Files that could not be read", num("parse_errors").toLocaleString()],
                  ["Time taken", `${report.timings?.total_s?.toFixed(1) ?? "?"} seconds`],
                ].map(([k, v]) => (
                  <div key={k} className="flex justify-between gap-4 border-b border-line py-2">
                    <dt className="text-muted">{k}</dt>
                    <dd className="font-semibold tabular-nums">{v}</dd>
                  </div>
                ))}
              </dl>
              {nearMisses.length > 0 && (
                <>
                  <h3 className="mt-6 text-sm font-semibold">Functions that almost made the list</h3>
                  <p className="mt-1 text-sm text-muted">These showed some signs, but too few. Test files are always skipped.</p>
                  <ul className="mt-2 space-y-3 text-sm">
                    {nearMisses.map((r) => (
                      <li key={r.function_id}>
                        <span className="font-mono text-xs break-all">{r.qualname}</span>
                        <span className="block text-xs break-all text-muted">{r.file}</span>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </details>
          </Panel>
        </section>
      </Body>
    </>
  );
}
