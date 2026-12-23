import type { ButtonHTMLAttributes, ReactNode } from "react";

const BUTTON = {
  primary: "bg-accent text-accent-ink hover:brightness-110",
  signal: "bg-signal text-signal-ink hover:brightness-105",
  quiet: "border border-line bg-surface text-ink hover:border-accent",
  sky: "border border-sky-line text-ink hover:border-signal",
} as const;
export type ButtonKind = keyof typeof BUTTON;

export function buttonClass(kind: ButtonKind = "primary") {
  return `inline-flex min-h-12 items-center justify-center gap-2.5 rounded-xl px-6 text-[15px] font-semibold whitespace-nowrap transition active:translate-y-px disabled:cursor-not-allowed disabled:opacity-60 ${BUTTON[kind]}`;
}

export function Button({ kind = "primary", className = "", ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { kind?: ButtonKind }) {
  return <button type="button" {...rest} className={`${buttonClass(kind)} ${className}`} />;
}

/** Full-width night scene at the top of every page. */
export function Scene({ children, scene }: { children: ReactNode; scene?: ReactNode }) {
  return (
    <div className="overflow-hidden bg-sky text-ink">
      <div className="mx-auto max-w-6xl px-4 sm:px-8">{children}</div>
      {scene}
    </div>
  );
}

export function Body({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`mx-auto max-w-6xl px-4 pt-10 pb-24 sm:px-8 sm:pt-14 ${className}`}>{children}</div>;
}

const TONES = {
  neutral: "bg-sunken text-ink",
  good: "bg-good-soft text-good",
  warn: "bg-warn-soft text-warn",
  bad: "bg-bad-soft text-bad",
} as const;
export type Tone = keyof typeof TONES;

const RISK: Record<string, [number, string]> = {
  low: [1, "Safe to try"],
  medium: [2, "Some care needed"],
  high: [3, "Risky to change"],
};

/** Three small bars, like a signal meter, so risk reads without relying on colour. */
export function Risk({ level }: { level: string }) {
  const [n, text] = RISK[level] ?? RISK.medium;
  return (
    <span className="inline-flex items-center gap-2.5 text-sm whitespace-nowrap">
      <span aria-hidden="true" className="flex items-end gap-[3px]">
        {[1, 2, 3].map((i) => (
          <span key={i} style={{ height: 4 + i * 4 }} className={`w-1.5 rounded-sm ${i > n ? "bg-line" : n === 3 ? "bg-bad" : "bg-ink"}`} />
        ))}
      </span>
      {text}
    </span>
  );
}

export function Notice({ tone = "neutral", title, children }: { tone?: Tone; title?: string; children?: ReactNode }) {
  return (
    <div role={tone === "bad" ? "alert" : undefined} className={`rounded-2xl p-5 text-[15px] ${TONES[tone]}`}>
      {title && <p className="font-semibold">{title}</p>}
      {children && <div className={title ? "mt-1" : ""}>{children}</div>}
    </div>
  );
}

export function Panel({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <section className={`rounded-2xl border border-line bg-surface ${className}`}>{children}</section>;
}

export function Spinner() {
  return (
    <span
      aria-hidden="true"
      className="inline-block h-4 w-4 shrink-0 animate-spin rounded-full border-2 border-current border-r-transparent"
    />
  );
}

export function Loading({ rows = 3 }: { rows?: number }) {
  return (
    <div role="status" className="space-y-3">
      <span className="sr-only">Loading</span>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="h-20 animate-pulse rounded-2xl bg-sunken" />
      ))}
    </div>
  );
}

export function PageLoading() {
  return (
    <>
      <Scene>
        <div className="h-72" />
      </Scene>
      <Body>
        <Loading />
      </Body>
    </>
  );
}

export const inputClass =
  "min-h-12 w-full min-w-0 rounded-xl border border-line bg-surface px-4 text-base text-ink placeholder:text-muted sm:text-[15px]";

export function CodeBlock({ children, className = "max-h-96" }: { children: string; className?: string }) {
  return (
    <pre
      tabIndex={0}
      aria-label="Code"
      className={`overflow-auto rounded-xl bg-sunken p-5 font-mono text-[13px] leading-relaxed text-ink ${className}`}
    >
      {children}
    </pre>
  );
}
