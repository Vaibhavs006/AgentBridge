import { Suspense } from "react";

import ReportView from "./ReportView";

export default function ReportPage({ params }: PageProps<"/reports/[id]">) {
  return (
    <Suspense fallback={<p className="text-sm text-zinc-500">Loading report…</p>}>
      <ReportView params={params} />
    </Suspense>
  );
}
