import { Suspense } from "react";

import { ReconShell } from "../../../components/layout/ReconShell";

export default function TransactionsLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={null}>
      <ReconShell>{children}</ReconShell>
    </Suspense>
  );
}
