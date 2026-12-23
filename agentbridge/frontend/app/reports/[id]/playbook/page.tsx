import { Suspense } from "react";

import { PageLoading } from "@/components/ui";

import PlaybookView from "./PlaybookView";

export default function PlaybookPage({ params }: PageProps<"/reports/[id]/playbook">) {
  return (
    <Suspense fallback={<PageLoading />}>
      <PlaybookView params={params} />
    </Suspense>
  );
}
