"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState, type FormEvent } from "react";

import { Bridge } from "@/components/Bridge";
import { Body, Button, Loading, Scene, Notice, Spinner } from "@/components/ui";
import { api, type ReportListItem } from "@/lib/api";
import { plural, projectName, when } from "@/lib/text";

const EXAMPLES = [
  { url: "https://github.com/django-helpdesk/django-helpdesk", label: "a support ticket app" },
  { url: "https://github.com/httpie/cli", label: "a command-line tool" },
  { url: "https://github.com/spring-projects/spring-petclinic", label: "a small Java app" },
];

const HERO_LAMPS = [6, 13, 19, 22, 30];

/** The one number that matters for a project right now, and what it means. */
function outcome(r: ReportListItem): { big: string; text: string; lit: boolean } {
  if (r.status === "running") return { big: "…", text: "Analysis in progress", lit: false };
  if (r.status === "failed") return { big: "!", text: "The last analysis failed", lit: false };
  const picked = Number(r.stats?.candidates ?? 0);
  if (!picked) return { big: "0", text: "Nothing here needs an agent", lit: false };
  if (!r.ai_reviewed) return { big: picked.toLocaleString(), text: `${picked === 1 ? "function" : "functions"} worth a look`, lit: false };
  const good = r.suitable ?? 0;
  if (r.confirmed === false)
    return { big: good.toLocaleString(), text: `possible ${good === 1 ? "fit" : "fits"}, not confirmed yet`, lit: false };
  return {
    big: good.toLocaleString(),
    text: good ? `good ${good === 1 ? "fit" : "fits"} for an agent` : "good fits. Leave it as it is",
    lit: good > 0,
  };
}

function ProjectCard({ r }: { r: ReportListItem }) {
  const o = outcome(r);
  const [owner, ...rest] = projectName(r.source).split("/");
  const total = Number(r.stats?.functions ?? 0);
  return (
    <li>
      <Link
        href={r.has_playbook ? `/reports/${r.id}/playbook` : `/reports/${r.id}`}
        className="group flex h-full flex-col justify-between gap-8 rounded-2xl border border-line bg-surface p-5 transition hover:-translate-y-0.5 hover:border-accent hover:shadow-[0_14px_32px_-20px_rgb(7_37_46/0.5)]"
      >
        <span>
          <span className="block font-display text-xl leading-tight font-bold break-words group-hover:text-accent">
            {rest.join("/") || owner}
          </span>
          <span className="mt-1 block text-sm text-muted">
            {[rest.length ? owner : null, r.created_at && when(r.created_at)].filter(Boolean).join(", ")}
          </span>
        </span>
        <span>
          <span className="flex items-baseline gap-2.5">
            <span className="font-display text-4xl font-bold tabular-nums">{o.big}</span>
            {o.lit && (
              <span aria-hidden="true" className="h-3 w-3 -translate-y-1 rounded-full bg-signal shadow-[0_0_0_4px_rgb(194_60_25/0.18)]" />
            )}
          </span>
          <span className="mt-1 block text-[15px]">{o.text}</span>
          {total > 0 && <span className="mt-0.5 block text-sm text-muted">{plural(total, "function")} read</span>}
        </span>
      </Link>
    </li>
  );
}

export default function Home() {
  const router = useRouter();
  const [source, setSource] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reports, setReports] = useState<ReportListItem[] | null>(null);
  const [offline, setOffline] = useState<string | null>(null);
  const [aiReady, setAiReady] = useState(true);

  useEffect(() => {
    api
      .reports()
      .then(setReports)
      .catch((e: Error) => setOffline(e.message));
    api
      .health()
      .then((h) => setAiReady(h.llm_configured))
      .catch(() => undefined);
  }, []);

  // One row per project: the newest run that has a playbook, otherwise the newest usable run.
  const projects = useMemo(() => {
    const groups = new Map<string, ReportListItem[]>();
    for (const r of reports ?? []) {
      const key = projectName(r.source);
      groups.set(key, [...(groups.get(key) ?? []), r]);
    }
    return [...groups.values()]
      .map(
        (runs) =>
          runs.find((r) => r.status === "running") ??
          runs.find((r) => r.ai_reviewed && r.confirmed !== false) ??
          runs.find((r) => r.ai_reviewed) ??
          runs.find((r) => r.has_playbook) ??
          runs.find((r) => r.status === "completed") ??
          runs[0],
      )
      .sort((a, b) => (b.created_at ?? "").localeCompare(a.created_at ?? ""));
  }, [reports]);

  async function analyze(target: string) {
    const value = target.trim();
    if (!value) {
      setError("Paste a GitHub link or a folder path first.");
      return;
    }
    setSource(value);
    setSubmitting(true);
    setError(null);
    try {
      const { id } = await api.analyze(value);
      router.push(`/reports/${id}`);
    } catch (e) {
      setError((e as Error).message);
      setSubmitting(false);
    }
  }

  return (
    <>
      <Scene scene={<Bridge lit={HERO_LAMPS} className="mt-4 block h-36 w-full sm:aspect-[1200/250] sm:h-auto" />}>
        <div className="max-w-3xl pt-10 sm:pt-16">
          <h1 className="text-[2.6rem] leading-[1.02] font-bold sm:text-7xl">Find where AI fits in your code</h1>
          <p className="mt-5 max-w-xl text-lg text-sky-muted sm:text-xl">
            Most code is better left alone. AgentBridge reads your project and points out the few functions where an AI agent would really
            help.
          </p>
          <form
            noValidate
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              analyze(source);
            }}
            className="mt-9"
          >
            <label htmlFor="source" className="text-[15px] font-semibold">
              GitHub link or folder on this computer
            </label>
            <div className="mt-2.5 flex flex-col gap-3 sm:flex-row sm:gap-0 sm:rounded-2xl sm:border sm:border-sky-line sm:bg-white sm:p-1.5 sm:focus-within:ring-4 sm:focus-within:border-signal sm:focus-within:ring-signal/20">
              <input
                id="source"
                value={source}
                onChange={(e) => {
                  setSource(e.target.value);
                  setError(null);
                }}
                placeholder="https://github.com/owner/project"
                autoComplete="off"
                autoCapitalize="none"
                spellCheck={false}
                aria-invalid={!!error}
                aria-describedby="source-help"
                className="min-h-14 w-full min-w-0 rounded-xl bg-white px-4 text-base text-[#10282e] placeholder:text-[#5b7076] sm:min-h-12 sm:outline-none!"
              />
              <Button kind="signal" type="submit" disabled={submitting} className="min-h-14 sm:min-h-12">
                {submitting && <Spinner />}
                {submitting ? "Starting" : "Analyze project"}
              </Button>
            </div>
            <p
              id="source-help"
              role={error ? "alert" : undefined}
              className={`mt-3 text-[15px] ${error ? "font-semibold text-signal" : "text-sky-muted"}`}
            >
              {error ?? "Reads 14 languages, including Python, JavaScript, Java, C#, Go and PHP. Your code is never changed."}
            </p>
          </form>
          <p className="mt-6 flex flex-wrap items-center gap-x-5 gap-y-1 text-[15px]">
            <span className="text-sky-muted">No project handy? Try</span>
            {EXAMPLES.map((x) => (
              <button
                key={x.url}
                type="button"
                disabled={submitting}
                onClick={() => analyze(x.url)}
                title={x.url}
                className="min-h-11 font-semibold underline decoration-signal decoration-2 underline-offset-[6px] hover:text-signal disabled:opacity-50"
              >
                {x.label}
              </button>
            ))}
          </p>
        </div>
      </Scene>

      <Body>
        {!aiReady && (
          <div className="mb-10">
            <Notice tone="warn" title="AI review is off">
              Projects can still be analyzed with fixed rules. To turn on AI review, add a Gemini key to agentbridge/.env and restart the
              backend.
            </Notice>
          </div>
        )}
        <h2 className="text-3xl font-bold">Your projects</h2>
        <div className="mt-6">
          {offline ? (
            <Notice tone="bad" title="Can't load your projects">
              {offline}
            </Notice>
          ) : reports === null ? (
            <Loading />
          ) : projects.length === 0 ? (
            <p className="text-lg text-muted">Nothing yet. Projects you analyze will appear here.</p>
          ) : (
            <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {projects.map((r) => (
                <ProjectCard key={r.id} r={r} />
              ))}
            </ul>
          )}
        </div>
      </Body>
    </>
  );
}
