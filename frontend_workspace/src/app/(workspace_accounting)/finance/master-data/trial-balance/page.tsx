'use client';

import { useState, useMemo } from 'react';
import { useRouter } from 'next/navigation';
import {
  Download,
  AlertTriangle,
  ChevronDown,
  ChevronRight,
} from 'lucide-react';
import { useTrialBalance } from '@/hooks/useLedger';
import { PostJournalModal } from '@/components/finance/PostJournalModal';

const PSP_ACCOUNTS = {
  '331': { name: 'Merchant Payable', check: (balance: number) => balance < 0 },
  '131': { name: 'Merchant Receivable', check: (balance: number) => balance > 0 },
  '1121': { name: 'Float', check: (balance: number) => balance < 0 },
  '1122': { name: 'Float', check: (balance: number) => balance < 0 },
  '1123': { name: 'Float', check: (balance: number) => balance < 0 },
};

export default function TrialBalancePage() {
  const router = useRouter();
  const [asOf, setAsOf] = useState(new Date().toISOString().split('T')[0]);
  const [currency, setCurrency] = useState('VND');
  const [expandedTypes, setExpandedTypes] = useState<Set<string>>(
    new Set(['ASSET', 'LIABILITY', 'EQUITY'])
  );
  const [postJournalOpen, setPostJournalOpen] = useState(false);

  const { data, isLoading, refetch } = useTrialBalance(asOf, currency);

  const toggleTypeExpand = (type: string) => {
    const newSet = new Set(expandedTypes);
    if (newSet.has(type)) {
      newSet.delete(type);
    } else {
      newSet.add(type);
    }
    setExpandedTypes(newSet);
  };

  const groupedByType = useMemo(() => {
    if (!data) return {};
    const groups: Record<string, typeof data.items> = {};
    data.items.forEach((item) => {
      if (!groups[item.type]) groups[item.type] = [];
      groups[item.type].push(item);
    });
    return groups;
  }, [data]);

  const handleExport = async () => {
    const response = await fetch(
      `/api/v1/trial-balance/export?as_of=${asOf}&currency=${currency}`
    );
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `trial-balance-${asOf}.xlsx`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const getBalanceColor = (item: any) => {
    const isAbnormal =
      (item.type === 'ASSET' && item.balanceType === 'CREDIT') ||
      (item.type === 'LIABILITY' && item.balanceType === 'DEBIT') ||
      (item.type === 'REVENUE' && item.balanceType === 'DEBIT');

    if (isAbnormal) return 'text-orange-600';

    const pspCheck =
      PSP_ACCOUNTS[item.code as keyof typeof PSP_ACCOUNTS]?.check;
    if (pspCheck && pspCheck(item.balance)) {
      return 'text-yellow-600 bg-yellow-50';
    }

    return 'text-gray-900';
  };

  if (isLoading) return <div className="p-4">Đang tải...</div>;
  if (!data)
    return <div className="p-4 text-red-600">Lỗi tải dữ liệu cân bằng</div>;

  return (
    <div className="space-y-4 p-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Bảng cân đối tài chính</h1>
        <button
          onClick={() => setPostJournalOpen(true)}
          className="px-4 py-2 bg-blue-600 text-white rounded hover:bg-blue-700 text-sm"
        >
          + Bút toán thủ công
        </button>
      </div>

      <div className="bg-white border rounded-lg p-4 space-y-3">
        <div className="grid grid-cols-3 gap-4">
          <div>
            <label className="block text-sm font-medium mb-1">
              Số dư đến ngày
            </label>
            <input
              type="date"
              value={asOf}
              onChange={(e) => setAsOf(e.target.value)}
              className="w-full px-3 py-2 border border-gray-300 rounded-md text-sm"
            />
          </div>
          <div>
            <label className="block text-sm font-medium mb-1">Tiền tệ</label>
            <select
              value={currency}
              onChange={(e) => setCurrency(e.target.value)}
              className="w-full px-3 py-2 border border-gray-300 rounded-md text-sm"
            >
              <option>VND</option>
              <option>USD</option>
              <option>USDT</option>
            </select>
          </div>
          <div className="flex items-end gap-2">
            <button
              onClick={() => refetch()}
              className="flex-1 px-4 py-2 bg-gray-600 text-white rounded hover:bg-gray-700 text-sm"
            >
              Tính lại
            </button>
            <button
              onClick={handleExport}
              className="px-4 py-2 border border-gray-300 rounded hover:bg-gray-50 flex items-center gap-2 text-sm"
            >
              <Download className="h-4 w-4" />
              Export
            </button>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-4 gap-4">
        <div className="bg-white border rounded-lg p-4">
          <div className="text-sm text-gray-600">Tổng tài sản</div>
          <div className="text-2xl font-bold text-gray-900">
            ₫{data.totalAssets.toLocaleString('vi-VN')}
          </div>
        </div>
        <div className="bg-white border rounded-lg p-4">
          <div className="text-sm text-gray-600">Tổng nợ phải trả</div>
          <div className="text-2xl font-bold text-gray-900">
            ₫{data.totalLiabilities.toLocaleString('vi-VN')}
          </div>
        </div>
        <div className="bg-white border rounded-lg p-4">
          <div className="text-sm text-gray-600">Vốn chủ sở hữu</div>
          <div className="text-2xl font-bold text-gray-900">
            ₫{data.totalEquity.toLocaleString('vi-VN')}
          </div>
        </div>
        <div className="bg-white border rounded-lg p-4">
          <div className="text-sm text-gray-600">Trạng thái</div>
          {data.isBalanced ? (
            <div className="text-2xl font-bold text-green-600">✓ Cân bằng</div>
          ) : (
            <div className="text-2xl font-bold text-red-600">
              ✗ Lệch ₫{data.imbalanceAmount.toLocaleString('vi-VN')}
            </div>
          )}
        </div>
      </div>

      <div className="bg-white border rounded-lg overflow-hidden">
        <table className="w-full">
          <thead>
            <tr className="bg-gray-50 border-b">
              <th className="text-left p-3 font-medium text-sm">Mã TK</th>
              <th className="text-left p-3 font-medium text-sm">Tên tài khoản</th>
              <th className="text-left p-3 font-medium text-sm">Loại</th>
              <th className="text-right p-3 font-medium text-sm">Phát sinh Nợ</th>
              <th className="text-right p-3 font-medium text-sm">Phát sinh Có</th>
              <th className="text-right p-3 font-medium text-sm">Số dư cuối</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(groupedByType).map(([type, items]) => (
              <tbody key={type}>
                <tr
                  onClick={() => toggleTypeExpand(type)}
                  className="bg-gray-50 cursor-pointer hover:bg-gray-100 border-t"
                >
                  <td colSpan={6} className="p-3 font-semibold text-sm">
                    <div className="flex items-center gap-2">
                      {expandedTypes.has(type) ? (
                        <ChevronDown className="h-4 w-4" />
                      ) : (
                        <ChevronRight className="h-4 w-4" />
                      )}
                      {type}
                    </div>
                  </td>
                </tr>
                {expandedTypes.has(type) &&
                  items.map((item) => (
                    <tr
                      key={item.accountId}
                      onClick={() =>
                        router.push(
                          `/finance/master-data/account-statement/${item.accountId}`
                        )
                      }
                      className="border-b hover:bg-gray-50 cursor-pointer"
                    >
                      <td className="p-3 text-sm">{item.code}</td>
                      <td className="p-3 text-sm">{item.name}</td>
                      <td className="p-3 text-sm text-gray-600">{item.type}</td>
                      <td className="p-3 text-sm text-right">
                        ₫{item.debitAmount.toLocaleString('vi-VN')}
                      </td>
                      <td className="p-3 text-sm text-right">
                        ₫{item.creditAmount.toLocaleString('vi-VN')}
                      </td>
                      <td
                        className={`p-3 text-sm text-right font-medium ${getBalanceColor(item)}`}
                      >
                        {PSP_ACCOUNTS[item.code as keyof typeof PSP_ACCOUNTS] && (
                          <AlertTriangle className="inline h-4 w-4 mr-1" />
                        )}
                        ₫{item.balance.toLocaleString('vi-VN')}
                      </td>
                    </tr>
                  ))}
              </tbody>
            ))}
          </tbody>
        </table>
      </div>

      <PostJournalModal
        open={postJournalOpen}
        onOpenChange={setPostJournalOpen}
      />
    </div>
  );
}
