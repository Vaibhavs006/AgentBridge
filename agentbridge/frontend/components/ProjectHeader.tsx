import Link from "next/link";
import type { ReactNode } from "react";

import { Scene } from "@/components/ui";
import { projectName, when } from "@/lib/text";

type Props = {
  id: string;
  source: string;
  finished?: string | null;
  active: "findings" | "plan";
  hasPlan: boolean;
  headline: string;
  children?: ReactNode;
  picture?: ReactNode;
};

/** The night band shared by the findings and plan pages: project, answer, picture, then the two steps. */
export function ProjectHeader({ id, source, finished, active, hasPlan, headline, children, picture }: Props) {
  const tab = (current: boolean) =>
    `inline-flex min-h-13 items-center rounded-t-xl px-4 text-[15px] whitespace-nowrap sm:px-5 font-semibold ${current ? "bg-canvas text-ink" : "text-sky-muted hover:text-ink"}`;
  return (
    <Scene>
      <p className="flex flex-wrap items-center gap-x-2.5 pt-6 text-[15px] text-sky-muted">
        <Link href="/" className="inline-flex min-h-11 items-center underline-offset-4 hover:text-ink hover:underline">
          Projects
        </Link>
        <span aria-hidden="true">/</span>
        <span className="font-semibold break-all text-ink">{projectName(source)}</span>
        {finished && <span className="w-full sm:ml-auto sm:w-auto">Analyzed {when(finished)}</span>}
      </p>
      <div className={picture ? "grid items-center gap-x-14 gap-y-9 pt-6 pb-10 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]" : "pt-6 pb-10"}>
        <div>
          <h1 className="text-4xl leading-[1.06] font-bold sm:text-5xl">{headline}</h1>
          {children}
        </div>
        {picture}
      </div>
      <nav aria-label="Project steps" className="flex gap-1">
        <Link href={`/reports/${id}`} aria-current={active === "findings" ? "page" : undefined} className={tab(active === "findings")}>
          What we found
        </Link>
        {hasPlan ? (
          <Link href={`/reports/${id}/playbook`} aria-current={active === "plan" ? "page" : undefined} className={tab(active === "plan")}>
            Action plan
          </Link>
        ) : (
          <span className="inline-flex min-h-13 items-center px-3 text-sm whitespace-nowrap text-sky-muted sm:px-5 sm:text-[15px]">
            Action plan, not made yet
          </span>
        )}
      </nav>
    </Scene>
  );
}
