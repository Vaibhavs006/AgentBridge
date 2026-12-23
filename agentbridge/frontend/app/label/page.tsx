"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";

import { Bridge } from "@/components/Bridge";
import { Body, Button, CodeBlock, Loading, Scene, Notice } from "@/components/ui";
import { api, type LabelTask } from "@/lib/api";

const NAME_KEY = "agentbridge.reviewer";
type Item = NonNullable<LabelTask["item"]>;

export default function LabelPage() {
  const [name, setName] = useState("");
  const [reviewer, setReviewer] = useState<string | null>(null);
  const [task, setTask] = useState<LabelTask | null>(null);
  const [previous, setPrevious] = useState<Item | null>(null);
  const [redo, setRedo] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (who: string) => {
    try {
      setTask(await api.labelTask(who));
      setNote("");
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    const t = setTimeout(() => {
      try {
        setName(localStorage.getItem(NAME_KEY) ?? "");
      } catch {
        /* storage unavailable */
      }
    }, 0);
    return () => clearTimeout(t);
  }, []);

  const item = redo ? previous : (task?.item ?? null);

  const answer = useCallback(
    async (label: boolean) => {
      if (!item || !reviewer || busy) return;
      setBusy(true);
      try {
        await api.saveLabel({ item_id: item.item_id, label, reviewer, note });
        setPrevious(item);
        setRedo(false);
        await load(reviewer);
        window.scrollTo({ top: 0 });
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setBusy(false);
      }
    },
    [item, reviewer, busy, note, load],
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.repeat || e.metaKey || e.ctrlKey || e.altKey || (e.target as HTMLElement).closest("input, textarea")) return;
      if (e.key.toLowerCase() === "y") answer(true);
      if (e.key.toLowerCase() === "n") answer(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [answer]);

  function start(e: FormEvent) {
    e.preventDefault();
    const who = name.trim();
    if (!who) return;
    try {
      localStorage.setItem(NAME_KEY, who);
    } catch {
      /* storage unavailable */
    }
    setReviewer(who);
    load(who);
  }

  if (!reviewer)
    return (
      <Scene scene={<Bridge lit={[4, 11, 19, 27, 34]} className="block h-36 w-full sm:aspect-[1200/250] sm:h-auto" />}>
        <div className="grid gap-x-16 gap-y-12 pt-10 pb-10 sm:pt-16 lg:grid-cols-[minmax(0,6fr)_minmax(0,5fr)]">
          <div>
            <h1 className="text-[2.6rem] leading-[1.02] font-bold sm:text-6xl">You be the judge</h1>
            <p className="mt-5 max-w-lg text-lg text-sky-muted">
              Read a function and say whether an AI agent would help. Your answers show how often AgentBridge is right.
            </p>
            <form onSubmit={start} className="mt-9 max-w-lg">
              <label htmlFor="name" className="text-[15px] font-semibold">
                Your name
              </label>
              <div className="mt-2.5 flex gap-3">
                <input
                  id="name"
                  required
                  maxLength={60}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="min-h-12 w-full min-w-0 rounded-xl bg-white px-4 text-base text-[#10282e]"
                />
                <Button kind="signal" type="submit">
                  Start
                </Button>
              </div>
              <p className="mt-3 text-[15px] text-sky-muted">
                Work alone and use the same name each time. Every answer is saved, so you can stop whenever you like.
              </p>
            </form>
          </div>
          <dl className="space-y-8 self-center text-lg">
            <div className="flex gap-5">
              <span
                aria-hidden="true"
                className="mt-2 h-3.5 w-3.5 shrink-0 rounded-full bg-signal shadow-[0_0_0_5px_rgb(194_60_25/0.18)]"
              />
              <div>
                <dt className="font-display text-2xl font-bold">Say yes</dt>
                <dd className="mt-1 text-sky-muted">
                  when it deals with messy text or unclear input, or needs judgement that fixed rules handle badly.
                </dd>
              </div>
            </div>
            <div className="flex gap-5">
              <span aria-hidden="true" className="mt-2 h-3.5 w-3.5 shrink-0 rounded-full border-2 border-sky-line" />
              <div>
                <dt className="font-display text-2xl font-bold">Say no</dt>
                <dd className="mt-1 text-sky-muted">when normal code is more exact, faster or safer. This is the usual answer.</dd>
              </div>
            </div>
          </dl>
        </div>
      </Scene>
    );

  if (!task)
    return (
      <Body>
        {error ? (
          <Notice tone="bad" title="Can't load the functions">
            {error}
          </Notice>
        ) : (
          <Loading />
        )}
      </Body>
    );

  return (
    <Body className="max-w-4xl">
      <div className="flex items-center justify-between gap-4 text-sm">
        <span className="font-semibold tabular-nums">
          {task.done} of {task.total} done
        </span>
        <span className="truncate text-muted">{reviewer}</span>
      </div>
      <div
        role="progressbar"
        aria-label="Labelling progress"
        aria-valuemin={0}
        aria-valuemax={task.total}
        aria-valuenow={task.done}
        className="mt-2 h-2 rounded-full bg-sunken"
      >
        <div
          className="h-2 rounded-full bg-accent transition-all"
          style={{ width: `${task.total ? (100 * task.done) / task.total : 0}%` }}
        />
      </div>

      {!item ? (
        <div className="mt-10">
          <h1 className="text-4xl font-bold">{task.total ? "All done. Thank you!" : "There is nothing to label yet"}</h1>
          <p className="mt-2 text-muted">
            {task.total ? "Your answers are saved." : "Run eval/build_sample.py to choose functions, then come back."}
          </p>
        </div>
      ) : (
        <>
          <h1 className="mt-9 text-4xl font-bold">Would an AI agent help here?</h1>
          <p className="mt-2 text-sm break-all text-muted">
            {item.function_id.split("::").pop()} from {item.repo}
            {item.url && (
              <a href={item.url} target="_blank" rel="noreferrer" className="ml-3 font-semibold whitespace-nowrap text-accent underline">
                Open on GitHub
              </a>
            )}
          </p>
          <div className="mt-5">
            <CodeBlock key={item.item_id} className="max-h-[50vh]">
              {item.code ?? "The code is not stored on this computer. Use the GitHub link above."}
            </CodeBlock>
          </div>
          <div className="sticky bottom-0 bg-canvas py-4">
            <div className="flex gap-3">
              <Button kind="quiet" disabled={busy} onClick={() => answer(false)} className="min-h-14 flex-1 text-lg">
                No <kbd className="hidden font-mono text-xs text-muted sm:inline">N</kbd>
              </Button>
              <Button kind="quiet" disabled={busy} onClick={() => answer(true)} className="min-h-14 flex-1 text-lg">
                Yes <kbd className="hidden font-mono text-xs text-muted sm:inline">Y</kbd>
              </Button>
            </div>
          </div>
          <label htmlFor="note" className="text-sm font-semibold">
            Why? <span className="font-normal text-muted">Optional</span>
          </label>
          <input
            id="note"
            value={note}
            maxLength={500}
            onChange={(e) => setNote(e.target.value)}
            className="mt-2 min-h-12 w-full rounded-xl border border-line bg-surface px-4 text-base"
          />
        </>
      )}
      {error && (
        <div className="mt-5">
          <Notice tone="bad" title="That answer was not saved">
            {error}
          </Notice>
        </div>
      )}
      {previous && (
        <button type="button" onClick={() => setRedo(!redo)} className="mt-5 min-h-11 text-sm font-semibold text-accent underline">
          {redo ? "Back to the next function" : "Change my last answer"}
        </button>
      )}
    </Body>
  );
}
