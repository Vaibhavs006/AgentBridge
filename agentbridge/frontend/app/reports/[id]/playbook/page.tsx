import { Suspense } from "react";

import PlaybookView from "./PlaybookView";

export default function PlaybookPage({ params }: PageProps<"/reports/[id]/playbook">) {
  return (
    <Suspense fallback={<p className="text-sm text-zinc-500">Loading playbook…</p>}>
      <PlaybookView params={params} />
    </Suspense>
  );
}
