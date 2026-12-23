import type { Signal } from "@/lib/api";

/** "https://github.com/owner/repo.git" -> "owner/repo"; "/Users/me/app" -> "app" */
export function projectName(source: string): string {
  const clean = source.replace(/\/+$/, "").replace(/\.git$/, "");
  const remote = clean.match(/^(?:https?:\/\/|ssh:\/\/|git@)[^/:]+[/:](.+)$/);
  return remote ? remote[1] : (clean.split("/").pop() ?? source);
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n.toLocaleString()} ${n === 1 ? one : many}`;
}

export function when(iso?: string | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  const minutes = Math.round((Date.now() - date.getTime()) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${plural(minutes, "minute")} ago`;
  if (minutes < 60 * 24) return `${plural(Math.round(minutes / 60), "hour")} ago`;
  return date.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export function githubLink(source: string, commit: string | null | undefined, file: string, line: number): string | null {
  const m = source.match(/^https:\/\/github\.com\/([\w.-]+\/[\w.-]+?)(?:\.git)?\/?$/);
  return m && commit ? `https://github.com/${m[1]}/blob/${commit}/${file.split("/").map(encodeURIComponent).join("/")}#L${line}` : null;
}

/** The analyser's signals in everyday words. */
export function plainSignal(s: Signal, complexity: number, libraries: string[] = []): string {
  const libs = libraries.length ? ` (${libraries.join(", ")})` : "";
  switch (s.kind) {
    case "orchestration_name":
      return "Its name suggests it coordinates work";
    case "messy_text":
      return "It makes sense of text written by people";
    case "text_library":
      return "It reads documents, emails or web pages";
    case "orchestration_class":
      return "It belongs to a class that coordinates work";
    case "external_io_direct":
      return `It talks to outside services${libs}`;
    case "external_io_module":
      return "Its file talks to outside services";
    case "high_complexity":
      return `It is very complex, with about ${complexity} paths through the code`;
    case "moderate_complexity":
      return `It is fairly complex, with about ${complexity} paths through the code`;
    case "high_call_fanout":
      return "It calls many other functions";
    default:
      return s.detail;
  }
}

const TELLING = [
  "messy_text",
  "text_library",
  "external_io_direct",
  "high_complexity",
  "high_call_fanout",
  "moderate_complexity",
  "orchestration_name",
];

/** The signal that says most about this function; the name alone says least. */
export function mainSignal(signals: Signal[]): Signal | undefined {
  return TELLING.map((k) => signals.find((s) => s.kind === k)).find(Boolean) ?? signals[0];
}

/** The analyser's risk reasons in everyday words. Anything else (such as the AI's own text) is kept. */
export function plainRisk(reason: string): string {
  let m: RegExpMatchArray | null;
  if (/^high complexity/.test(reason)) return "It handles many cases, so a small change can break one of them";
  if (/^moderate complexity/.test(reason)) return "It handles quite a few cases, so test it well";
  if ((m = reason.match(/^module is highly coupled \(fan-in (\d+), fan-out (\d+)\)/)))
    return `Its file is closely tied to ${plural(Number(m[1]) + Number(m[2]), "other file")}`;
  if ((m = reason.match(/^(\d+) internal modules depend/))) return `${plural(Number(m[1]), "other file")} rely on its file`;
  if (/circular import/.test(reason)) return "Its file is part of an import loop";
  if ((m = reason.match(/^performs side-effecting I\/O \((.+)\)/))) return `It changes data outside the program (${m[1]})`;
  if (/^self-contained/.test(reason)) return "Nothing special: it is small and stands alone";
  return reason;
}

export const FRAMEWORK_HELP: Record<string, string> = {
  PydanticAI: "One AI call with a checked, typed answer",
  LangGraph: "A multi-step AI workflow with branches",
  CrewAI: "Several AI roles working together",
};
