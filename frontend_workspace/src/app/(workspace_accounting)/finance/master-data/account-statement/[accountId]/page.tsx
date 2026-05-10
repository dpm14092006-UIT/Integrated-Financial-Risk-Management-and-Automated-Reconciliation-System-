'use client';

import { useState, useMemo } from 'react';
import { ChevronLeft } from 'lucide-react';
import Link from 'next/link';
import { useAccountStatement } from '@/hooks/useLedger';

interface JournalEntryDetail {
  entryId: string;
  entryDate: string;
  reference: string;
  description: string;
  createdBy: string;
  lines: {
    accountId: string;
    code: string;
    name: string;
    debit: number;
    credit: number;
  }[];
}

const ITEMS_PER_PAGE = 50;

export default function AccountStatementPage({
  params,
}: {
  params: { accountId: string };
}) {
  const [fromDate, setFromDate] = useState(
    new Date(new Date().getFullYear(), new Date().getMonth(), 1)
      .toISOString()
      .split('T')[0]
  );
  const [toDate, setToDate] = useState(
    new Date().toISOString().split('T')[0]
  );
  const [currentPage, setCurrentPage] = useState(1);
  const [selectedEntry, setSelectedEntry] = useState<JournalEntryDetail | null>(
    null
  );

  const { data, isLoading } = useAccountStatement(
    params.accountId,
    fromDate,
    toDate
  );

  const paginatedLines = useMemo(() => {
    if (!data) return { lines: [], totalPages: 0 };
    const start = (currentPage - 1) * ITEMS_PER_PAGE;
    const end = start + ITEMS_PER_PAGE;
    return {
      lines: data.lines.slice(start, end),
      totalPages: Math.ceil(data.lines.length / ITEMS_PER_PAGE),
    };
  }, [data, currentPage]);

  if (isLoading) return <div className="p-4">Đang tải...</div>;
  if (!data) return <div className="p-4 text-red-600">Lỗi tải dữ liệu</div>;

  return (
    <div className="space-y-4 p-4">
      <div className="flex items-center gap-2 text-gray-600 mb-4">
        <Link
          href="/finance/master-data/trial-balance"
          className="flex items-center gap-1 hover:text-gray-900"
        >
          <ChevronLeft className="h-4 w-4" />
          Master data
        </Link>
        <span>›</span>
        <Link
          href="/finance/master-data/trial-balance"
          className="hover:text-gray-900"
        >
          Trial balance
        </Link>
        <span>›</span>
        <span className="text-gray-900 font-medium">
          {data.code} {data.name}
        </span>
      </div>

      <div className="bg-white border rounded-lg p-4 space-y-3">
        <div className="grid grid-cols-2 gap-4">
          <div>
            <label className="block text-sm font-medium mb-1">Từ ngày</label>
            <input
              type="date"
              value={fromDate}
              onChange={(e) => {
                setFromDate(e.target.value);
                setCurrentPage(1);
              }}
              className="w-full px-3 py-2 border border-gray-300 rounded-md text-sm"
            />
          </div>
          <div>
            <label className="block text-sm font-medium mb-1">Đến ngày</label>
            <input
              type="date"
              value={toDate}
              onChange={(e) => {
                setToDate(e.target.value);
                setCurrentPage(1);
              }}
              className="w-full px-3 py-2 border border-gray-300 rounded-md text-sm"
            />
          </div>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-4">
        <div className="bg-white border rounded-lg p-4">
          <div className="text-sm text-gray-600">Số dư đầu kỳ</div>
          <div className="text-2xl font-bold text-gray-900">
            ₫{data.openingBalance.toLocaleString('vi-VN')}
          </div>
        </div>
        <div className="bg-white border rounded-lg p-4">
          <div className="text-sm text-gray-600">Số dư cuối kỳ</div>
          <div className="text-2xl font-bold text-gray-900">
            ₫{data.closingBalance.toLocaleString('vi-VN')}
          </div>
        </div>
      </div>

      <div className="bg-white border rounded-lg overflow-hidden">
        <table className="w-full">
          <thead>
            <tr className="bg-gray-50 border-b">
              <th className="text-left p-3 font-medium text-sm">Ngày</th>
              <th className="text-left p-3 font-medium text-sm">Chứng từ</th>
              <th className="text-left p-3 font-medium text-sm">Diễn giải</th>
              <th className="text-right p-3 font-medium text-sm">Nợ</th>
              <th className="text-right p-3 font-medium text-sm">Có</th>
              <th className="text-right p-3 font-medium text-sm">Số dư lũy kế</th>
            </tr>
          </thead>
          <tbody>
            {paginatedLines.lines.map((line) => (
              <tr
                key={`${line.entryId}-${line.description}`}
                onClick={() => {
                  setSelectedEntry({
                    entryId: line.entryId,
                    entryDate: line.entryDate,
                    reference: line.reference,
                    description: line.description,
                    createdBy: 'System',
                    lines: [],
                  });
                }}
                className="border-b hover:bg-gray-50 cursor-pointer"
              >
                <td className="p-3 text-sm">{line.entryDate}</td>
                <td className="p-3 text-sm font-mono">{line.reference}</td>
                <td className="p-3 text-sm">{line.description}</td>
                <td className="p-3 text-sm text-right">
                  {line.debit > 0
                    ? `₫${line.debit.toLocaleString('vi-VN')}`
                    : ''}
                </td>
                <td className="p-3 text-sm text-right">
                  {line.credit > 0
                    ? `₫${line.credit.toLocaleString('vi-VN')}`
                    : ''}
                </td>
                <td
                  className={`p-3 text-sm text-right font-medium ${
                    line.balance < 0 ? 'text-red-600' : 'text-gray-900'
                  }`}
                >
                  ₫{line.balance.toLocaleString('vi-VN')}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {paginatedLines.totalPages > 1 && (
        <div className="flex items-center justify-center gap-2">
          <button
            onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
            disabled={currentPage === 1}
            className="px-3 py-1 border border-gray-300 rounded disabled:opacity-50"
          >
            Trước
          </button>
          <span className="text-sm text-gray-600">
            Trang {currentPage} / {paginatedLines.totalPages}
          </span>
          <button
            onClick={() =>
              setCurrentPage((p) => Math.min(paginatedLines.totalPages, p + 1))
            }
            disabled={currentPage === paginatedLines.totalPages}
            className="px-3 py-1 border border-gray-300 rounded disabled:opacity-50"
          >
            Sau
          </button>
        </div>
      )}

      {selectedEntry && (
        <div
          className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center"
          onClick={() => setSelectedEntry(null)}
        >
          <div
            className="bg-white rounded-lg shadow-lg w-full max-w-2xl max-h-[80vh] overflow-y-auto"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="sticky top-0 bg-white border-b p-4">
              <h2 className="text-lg font-semibold">Chi tiết bút toán</h2>
            </div>

            <div className="p-4 space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <div className="text-sm text-gray-600">Ngày</div>
                  <div className="text-base font-medium">
                    {selectedEntry.entryDate}
                  </div>
                </div>
                <div>
                  <div className="text-sm text-gray-600">Chứng từ</div>
                  <div className="text-base font-medium font-mono">
                    {selectedEntry.reference}
                  </div>
                </div>
              </div>

              <div>
                <div className="text-sm text-gray-600">Diễn giải</div>
                <div className="text-base">{selectedEntry.description}</div>
              </div>

              <div>
                <div className="text-sm text-gray-600 mb-2">Các dòng bút toán</div>
                <table className="w-full text-sm">
                  <thead>
                    <tr className="bg-gray-50 border-b">
                      <th className="text-left p-2">Mã TK</th>
                      <th className="text-left p-2">Tên TK</th>
                      <th className="text-right p-2">Nợ</th>
                      <th className="text-right p-2">Có</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selectedEntry.lines.map((line, idx) => (
                      <tr key={idx} className="border-b">
                        <td className="p-2">{line.code}</td>
                        <td className="p-2">{line.name}</td>
                        <td className="p-2 text-right">
                          {line.debit > 0
                            ? `₫${line.debit.toLocaleString('vi-VN')}`
                            : ''}
                        </td>
                        <td className="p-2 text-right">
                          {line.credit > 0
                            ? `₫${line.credit.toLocaleString('vi-VN')}`
                            : ''}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="border-t p-4 flex justify-end">
              <button
                onClick={() => setSelectedEntry(null)}
                className="px-4 py-2 border border-gray-300 rounded hover:bg-gray-50"
              >
                Đóng
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
