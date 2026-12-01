"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { Badge, Card, ErrorBox } from "@/components/ui";
import { api, type ReportListItem } from "@/lib/api";

const EXAMPLES = ["https://github.com/pallets/itsdangerous", "https://github.com/psf/requests"];

export default function Home() {
  const router = useRouter();
  const [source, setSource] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reports, setReports] = useState<ReportListItem[] | null>(null);
  const [health, setHealth] = useState<{ llm_configured: boolean; gemini_model: string; complexity_threshold: number } | null>(null);

  useEffect(() => {
    api.reports().then(setReports).catch((e: Error) => setError(e.message));
    api.health().then(setHealth).catch(() => undefined);
  }, []);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!source.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      const { id } = await api.analyze(source.trim());
      router.push(`/reports/${id}`);
    } catch (err) {
      setError((err as Error).message);
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Analyze a codebase</h1>
        <p className="mt-1 max-w-2xl text-sm text-zinc-600 dark:text-zinc-400">
          AgentBridge reads a Python repository, finds functions that could benefit from an LLM agent, and writes a
          modernization playbook. The original code is only read, never modified.
        </p>
      </div>

      <Card>
        <form onSubmit={onSubmit} className="space-y-3">
          <label htmlFor="source" className="block text-sm font-medium">
            Git repository URL or absolute local folder path
          </label>
          <div className="flex flex-col gap-2 sm:flex-row">
            <input
              id="source"
              value={source}
              onChange={(e) => setSource(e.target.value)}
              placeholder="https://github.com/owner/repo  or  /path/to/project"
              className="min-w-0 flex-1 rounded-md border border-zinc-300 bg-white px-3 py-2 font-mono text-sm outline-none focus:border-zinc-500 dark:border-zinc-700 dark:bg-zinc-950"
            />
            <button
              type="submit"
              disabled={submitting || !source.trim()}
              className="rounded-md bg-zinc-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-40 dark:bg-zinc-100 dark:text-zinc-900"
            >
              {submitting ? "Starting…" : "Analyze"}
            </button>
          </div>
          <div className="flex flex-wrap gap-2 text-xs text-zinc-500">
            Try:
            {EXAMPLES.map((ex) => (
              <button key={ex} type="button" onClick={() => setSource(ex)} className="font-mono underline">
                {ex.replace("https://github.com/", "")}
              </button>
            ))}
          </div>
          {health && (
            <p className="text-xs text-zinc-500">
              Complexity threshold {health.complexity_threshold} · LLM:{" "}
              {health.llm_configured ? health.gemini_model : "not configured (playbooks will be heuristics-only)"}
            </p>
          )}
        </form>
      </Card>

      {error && <ErrorBox message={error} />}

      <Card title="Recent analyses">
        {reports === null ? (
          <p className="text-sm text-zinc-500">Loading…</p>
        ) : reports.length === 0 ? (
          <p className="text-sm text-zinc-500">No analyses yet.</p>
        ) : (
          <ul className="divide-y divide-zinc-100 dark:divide-zinc-800">
            {reports.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-3 py-2 text-sm">
                <Link href={`/reports/${r.id}`} className="min-w-0 flex-1 truncate font-mono hover:underline">
                  {r.source}
                </Link>
                <Badge tone={r.status === "completed" ? "green" : r.status === "failed" ? "red" : "amber"}>{r.status}</Badge>
                {typeof r.stats?.candidates === "number" && <Badge>{r.stats.candidates} candidates</Badge>}
                {r.has_playbook && (
                  <Link href={`/reports/${r.id}/playbook`} className="text-xs underline">
                    playbook
                  </Link>
                )}
                <span className="text-xs text-zinc-500">{r.created_at ? new Date(r.created_at).toLocaleString() : ""}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
