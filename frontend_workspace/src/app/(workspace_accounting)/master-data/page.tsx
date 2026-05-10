import Link from 'next/link';

export default function MasterDataPage() {
  return (
    <section className="page">
      <h1>Master Data</h1>
      <p>Workspace for chart of accounts, entities, and general ledger management.</p>

      <div className="mt-6 space-y-3">
        <Link
          href="/finance/master-data/trial-balance"
          className="block p-4 border border-gray-300 rounded hover:bg-gray-50"
        >
          <h3 className="font-semibold text-lg">Bảng cân đối tài chính</h3>
          <p className="text-sm text-gray-600">Xem số dư cuối kỳ toàn bộ tài khoản</p>
        </Link>

        <Link
          href="/finance/master-data/account-statement"
          className="block p-4 border border-gray-300 rounded hover:bg-gray-50"
        >
          <h3 className="font-semibold text-lg">Sổ cái chi tiết</h3>
          <p className="text-sm text-gray-600">Xem lịch sử giao dịch từng tài khoản</p>
        </Link>
      </div>
    </section>
  );
}
