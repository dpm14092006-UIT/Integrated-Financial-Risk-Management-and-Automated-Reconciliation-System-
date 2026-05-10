
import { AccountStatementView } from "@/components/finance/AccountStatementView";

export default function AccountStatementPage({ params }: { params: { accountId: string } }) {
  return <AccountStatementView accountId={params.accountId} />;
}
