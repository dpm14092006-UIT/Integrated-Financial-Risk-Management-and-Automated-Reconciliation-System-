import { ReconShell } from "../../../components/layout/ReconShell";
import { Suspense } from "react";

export default function MasterDataLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={null}>
      <ReconShell>{children}</ReconShell>
    </Suspense>
  );
}
