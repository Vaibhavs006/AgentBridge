import { Suspense } from "react";

import { PageLoading } from "@/components/ui";

import ReportView from "./ReportView";

export default function ReportPage({ params }: PageProps<"/reports/[id]">) {
  return (
    <Suspense fallback={<PageLoading />}>
      <ReportView params={params} />
    </Suspense>
  );
}
