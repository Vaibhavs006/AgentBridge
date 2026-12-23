"use client";

import Link from "next/link";
import { use, useEffect, useState } from "react";

import { Lights } from "@/components/Lights";
import { ProjectHeader } from "@/components/ProjectHeader";
import { Body, Button, CodeBlock, Notice, PageLoading, Panel, Risk, Spinner, buttonClass } from "@/components/ui";
import { api, type Playbook, type PlaybookEntry, type Scaffold } from "@/lib/api";
import { FRAMEWORK_HELP, mainSignal, plainRisk, plainSignal, plural } from "@/lib/text";

const PAGE = 10;

function failureText(plan: Playbook): string {
  if (!plan.quota_resets_at) return "Google's AI service is busy or not answering. Try again in a few minutes. Nothing was lost.";
  const at = new Date(plan.quota_resets_at).toLocaleString(undefined, { weekday: "long", hour: "numeric", minute: "2-digit" });
  return `Today's free Gemini limit is used up. It resets on ${at}. Nothing was lost.`;
}

function StarterCode({ reportId, functionId }: { reportId: string; functionId: string }) {
  const [scaffold, setScaffold] = useState<Scaffold | null>(null);
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function toggle() {
    setOpen(!open);
    if (!scaffold)
      api
        .scaffold(reportId, functionId)
        .then(setScaffold)
        .catch((e: Error) => setError(e.message));
  }

  function download(s: Scaffold) {
    const url = URL.createObjectURL(new Blob([s.code], { type: "text/x-python" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = s.filename;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function copy(s: Scaffold) {
    try {
      await navigator.clipboard.writeText(s.code);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Copying was blocked by the browser. Use Download instead.");
    }
  }

  return (
    <div className="mt-6">
      <Button onClick={toggle} aria-expanded={open}>
        {open ? "Hide starter code" : "Get starter code"}
      </Button>
      {error && (
        <div className="mt-3">
          <Notice tone="bad">{error}</Notice>
        </div>
      )}
      {open && scaffold && (
        <div className="mt-4">
          <p className="text-sm text-muted">A starting point, not finished code. Work through the TODO notes inside before you use it.</p>
          <div className="my-3 flex flex-wrap gap-3">
            <Button kind="quiet" onClick={() => copy(scaffold)}>
              {copied ? "Copied" : "Copy"}
            </Button>
            <Button kind="quiet" onClick={() => download(scaffold)}>
              Download
            </Button>
          </div>
          <CodeBlock>{scaffold.code}</CodeBlock>
        </div>
      )}
    </div>
  );
}

function Recommendation({ e, reportId }: { e: PlaybookEntry; reportId: string }) {
  return (
    <Panel className="grid gap-x-14 gap-y-8 p-5 sm:p-9 lg:grid-cols-[minmax(0,1fr)_15rem]">
      <div className="min-w-0">
        <h3 className="font-display text-2xl leading-tight font-bold sm:text-[1.7rem]">{e.agent_role}</h3>
        <p className="mt-4 text-[17px] text-muted">{e.rationale}</p>
        <h4 className="mt-8 text-lg font-semibold">What to do</h4>
        <ol className="mt-4">
          {e.refactoring_steps.map((step, i) => (
            <li key={step} className="relative flex gap-4 pb-6 last:pb-0">
              {i < e.refactoring_steps.length - 1 && (
                <span aria-hidden="true" className="absolute top-8 bottom-0 left-[15px] w-0.5 bg-line" />
              )}
              <span
                aria-hidden="true"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent-soft text-sm font-bold text-accent"
              >
                {i + 1}
              </span>
              <span className="min-w-0 pt-1 break-words">{step.replaceAll("`", "")}</span>
            </li>
          ))}
        </ol>
        <StarterCode reportId={reportId} functionId={e.function_id} />
      </div>
      <dl className="grid content-start gap-5 border-t border-line pt-5 text-sm sm:grid-cols-2 lg:grid-cols-1 lg:border-t-0 lg:pt-0">
        <div>
          <dt className="text-muted">Function</dt>
          <dd className="mt-1 font-mono text-xs font-semibold break-all">{e.qualname}</dd>
          <dd className="mt-1 text-xs break-all text-muted">
            {e.file}, line {e.lineno}
          </dd>
        </div>
        <div>
          <dt className="text-muted">Suggested tool</dt>
          <dd className="mt-1 font-semibold">{e.framework}</dd>
          {FRAMEWORK_HELP[e.framework] && <dd className="mt-1 text-xs text-muted">{FRAMEWORK_HELP[e.framework]}</dd>}
        </div>
        <div>
          <dt className="text-muted">Risk</dt>
          <dd className="mt-1.5">
            <Risk level={e.risk_level} />
          </dd>
          <dd className="mt-2">
            <details>
              <summary className="text-xs text-muted underline">Why</summary>
              <ul className="mt-2 list-disc space-y-1 pl-4 text-xs">
                {e.risks.map((r) => (
                  <li key={r}>{plainRisk(r)}</li>
                ))}
              </ul>
            </details>
          </dd>
        </div>
        {e.confidence !== null && (
          <div>
            <dt className="text-muted">How sure the AI says it is</dt>
            <dd className="mt-1 font-semibold">{Math.round(e.confidence * 100)}%</dd>
            <dd className="mt-1 text-xs text-muted">Its own guess, not a measured score</dd>
          </div>
        )}
      </dl>
    </Panel>
  );
}

function ShortList({ entries, text }: { entries: PlaybookEntry[]; text: (e: PlaybookEntry) => string }) {
  const [limit, setLimit] = useState(PAGE);
  return (
    <>
      <Panel className="mt-6 overflow-hidden">
        <ul className="divide-y divide-line">
          {entries.slice(0, limit).map((e) => (
            <li key={e.function_id} className="px-4 py-5 sm:px-6">
              <p className="font-mono text-[15px] font-semibold break-all" title={`${e.file}:${e.lineno}`}>
                {e.qualname}
              </p>
              <p className="mt-1.5 max-w-prose text-[15px] text-muted">{text(e)}</p>
            </li>
          ))}
        </ul>
      </Panel>
      {entries.length > limit && (
        <Button kind="quiet" className="mt-4" onClick={() => setLimit(limit + 20)}>
          Show {Math.min(20, entries.length - limit)} more of {entries.length - limit}
        </Button>
      )}
    </>
  );
}

export default function PlaybookView({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [plan, setPlan] = useState<Playbook | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [retryError, setRetryError] = useState<string | null>(null);

  useEffect(() => {
    api
      .playbook(id)
      .then(setPlan)
      .catch((e: Error) => setError(e.message));
  }, [id]);

  async function reviewRest(before: number) {
    setBusy(true);
    setRetryError(null);
    try {
      const next = await api.createPlaybook(id);
      setPlan(next);
      if (next.entries.filter((e) => e.framework_source !== "llm" || e.by_backup).length >= before) setRetryError(failureText(next));
    } catch (e) {
      setRetryError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (error)
    return (
      <Body className="space-y-5">
        <h1 className="text-4xl font-bold">There is no action plan yet</h1>
        <p className="text-muted">Open the project and choose &quot;Make my action plan&quot;.</p>
        <Link href={`/reports/${id}`} className={buttonClass()}>
          Open project
        </Link>
      </Body>
    );
  if (!plan) return <PageLoading />;

  const reviewed = plan.entries.filter((e) => e.framework_source === "llm");
  const good = reviewed.filter((e) => e.recommended);
  const bad = reviewed.filter((e) => !e.recommended);
  const waiting = plan.entries.filter((e) => e.framework_source !== "llm");

  const reviewers = [...new Set(reviewed.map((e) => e.reviewed_by ?? plan.model).filter(Boolean))].join(" and ");
  const failed = !reviewed.length && plan.fallback_reason?.startsWith("LLM call failed");

  const backup = reviewed.filter((e) => e.by_backup).length;

  const headline = !plan.entries.length
    ? "Nothing here needs an AI agent"
    : !reviewed.length
      ? "The AI has not read this project yet"
      : good.length && backup
        ? `${plural(good.length, "possible fit")}, not confirmed yet`
        : good.length
          ? `Start with ${good.length === 1 ? "this function" : `these ${good.length} functions`}`
          : waiting.length
            ? "No good fit so far"
            : "Leave this code as it is";

  return (
    <>
      <ProjectHeader
        id={id}
        source={plan.source}
        finished={plan.created_at}
        active="plan"
        hasPlan
        headline={headline}
        picture={
          reviewed.length > 0 && (
            <Lights
              total={plan.entries.length}
              lit={good.length}
              label={`The AI said yes to ${good.length} of the ${reviewed.length} it read.`}
            />
          )
        }
      >
        <p className="mt-4 max-w-md text-lg text-sky-muted">
          {reviewed.length > 0
            ? `This is one AI's advice (${reviewers}), so check it before you act on it.`
            : plan.entries.length > 0 && "Our rules picked some functions. The AI still has to read them."}
        </p>
      </ProjectHeader>
      <Body className="space-y-16">
        {(good.length > 0 || backup > 0) && (
          <section aria-label="Recommended">
            {backup > 0 && (
              <div className="mb-8 max-w-2xl space-y-4">
                <Notice tone="warn" title="Reviewed by a smaller, less careful AI">
                  The main model has no free requests left today, so a backup answered for {plural(backup, "function")}. It tends to say yes
                  too easily. Check again with the main model before you rely on this.
                </Notice>
                <Button kind="quiet" disabled={busy} onClick={() => reviewRest(backup + waiting.length)}>
                  {busy && <Spinner />}
                  {busy ? "Checking again" : "Check again with the main model"}
                </Button>
                {retryError && <Notice tone="warn">{retryError}</Notice>}
              </div>
            )}
            {good.length > 0 && (
              <div className="space-y-6">
                {good.map((e) => (
                  <Recommendation key={e.function_id} e={e} reportId={id} />
                ))}
              </div>
            )}
          </section>
        )}

        {waiting.length > 0 && (
          <section aria-labelledby="waiting">
            <h2 id="waiting" className="text-3xl font-bold">
              Not reviewed yet ({waiting.length})
            </h2>
            <p className="mt-2 max-w-2xl text-muted">Our rules picked these, but the AI has not read them. Treat them as maybes.</p>
            <div className="mt-4 flex flex-wrap items-center gap-4">
              <Button kind={good.length ? "quiet" : "primary"} disabled={busy} onClick={() => reviewRest(waiting.length)}>
                {busy && <Spinner />}
                {busy ? "The AI is reading them" : `Review ${waiting.length === 1 ? "it" : `these ${waiting.length}`} with AI`}
              </Button>
              {busy && <span className="text-sm text-muted">This can take a few minutes.</span>}
            </div>
            {!backup && (retryError || failed) && (
              <div className="mt-4 max-w-2xl">
                <Notice tone="warn">{retryError ?? failureText(plan)}</Notice>
              </div>
            )}
            <ShortList
              entries={waiting}
              text={(e) => {
                const s = mainSignal(e.heuristic_signals);
                return s ? `${plainSignal(s, e.complexity)}.` : "Picked by the rules.";
              }}
            />
          </section>
        )}

        {bad.length > 0 && (
          <section aria-labelledby="leave">
            <h2 id="leave" className="text-3xl font-bold">
              Better left as normal code ({bad.length})
            </h2>
            <p className="mt-2 max-w-2xl text-muted">The AI read these and advises against an agent.</p>
            <ShortList entries={bad} text={(e) => e.rationale} />
          </section>
        )}
      </Body>
    </>
  );
}
