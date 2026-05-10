'use client';

import { useState, useCallback, useMemo } from 'react';
import { X, AlertCircle } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { AccountCombobox } from './AccountCombobox';
import { usePostJournalEntry } from '@/hooks/useLedger';
import { useGlobalToast } from '@/components/ui/ToastProvider';

interface JournalLine {
  id: string;
  drAccountId: string | null;
  drAmount: number;
  crAccountId: string | null;
  crAmount: number;
  currency: string;
  note: string;
}

interface PostJournalModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function PostJournalModal({ open, onOpenChange }: PostJournalModalProps) {
  const [entryDate, setEntryDate] = useState(
    new Date().toISOString().split('T')[0]
  );
  const [reference, setReference] = useState('');
  const [description, setDescription] = useState('');
  const [lines, setLines] = useState<JournalLine[]>([
    {
      id: '1',
      drAccountId: null,
      drAmount: 0,
      crAccountId: null,
      crAmount: 0,
      currency: 'VND',
      note: '',
    },
  ]);

  const mutation = usePostJournalEntry();
  const { addToast } = useGlobalToast();

  const totals = useMemo(() => {
    const totalDebit = lines.reduce((sum, line) => sum + line.drAmount, 0);
    const totalCredit = lines.reduce((sum, line) => sum + line.crAmount, 0);
    const diff = Math.abs(totalDebit - totalCredit);
    const isBalanced = diff < 0.01;

    return { totalDebit, totalCredit, diff, isBalanced };
  }, [lines]);

  const isValid = useMemo(() => {
    return (
      description.trim() &&
      lines.some((l) => l.drAccountId && l.drAmount > 0) &&
      lines.some((l) => l.crAccountId && l.crAmount > 0) &&
      totals.isBalanced
    );
  }, [description, lines, totals]);

  const handleAddLine = useCallback(() => {
    setLines((prev) => [
      ...prev,
      {
        id: String(Math.max(...prev.map((l) => parseInt(l.id)), 0) + 1),
        drAccountId: null,
        drAmount: 0,
        crAccountId: null,
        crAmount: 0,
        currency: 'VND',
        note: '',
      },
    ]);
  }, []);

  const handleRemoveLine = useCallback((id: string) => {
    setLines((prev) => prev.filter((l) => l.id !== id));
  }, []);

  const handleLineChange = useCallback(
    (id: string, field: string, value: any) => {
      setLines((prev) =>
        prev.map((l) => (l.id === id ? { ...l, [field]: value } : l))
      );
    },
    []
  );

  const handleSubmit = useCallback(async () => {
    const ref =
      reference || `MAN-${entryDate.replace(/-/g, '')}-${Date.now() % 1000}`;

    const entry = {
      entryDate,
      reference: ref,
      description,
      lines: lines
        .filter((l) => l.drAccountId && l.drAmount > 0)
        .map((l) => ({
          accountId: l.drAccountId!,
          debit: l.drAmount,
          credit: 0,
          currency: l.currency,
          note: l.note,
        }))
        .concat(
          lines
            .filter((l) => l.crAccountId && l.crAmount > 0)
            .map((l) => ({
              accountId: l.crAccountId!,
              debit: 0,
              credit: l.crAmount,
              currency: l.currency,
              note: l.note,
            }))
        ),
    };

    mutation.mutate(entry, {
      onSuccess: (result) => {
        addToast(`Bút toán ${ref} đã lưu · Double-entry validated`, 'success');
        onOpenChange(false);
        setEntryDate(new Date().toISOString().split('T')[0]);
        setReference('');
        setDescription('');
        setLines([
          {
            id: '1',
            drAccountId: null,
            drAmount: 0,
            crAccountId: null,
            crAmount: 0,
            currency: 'VND',
            note: '',
          },
        ]);
      },
    });
  }, [entryDate, reference, description, lines, mutation, onOpenChange]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center">
      <div className="bg-white rounded-lg shadow-lg w-full max-w-2xl max-h-[90vh] overflow-y-auto">
        <div className="sticky top-0 bg-white border-b p-4 flex items-center justify-between">
          <div>
            <h2 className="text-lg font-semibold">Nhập bút toán thủ công</h2>
            <p className="text-sm text-gray-500">
              Bút toán append-only — không thể chỉnh sửa sau khi lưu
            </p>
          </div>
          <button
            onClick={() => onOpenChange(false)}
            className="p-1 hover:bg-gray-100 rounded"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="p-4 space-y-4">
          {mutation.error && (
            <div className="flex gap-2 p-3 bg-red-50 border border-red-200 rounded text-red-700 text-sm">
              <AlertCircle className="h-4 w-4 mt-0.5 flex-shrink-0" />
              <span>{mutation.error.message}</span>
            </div>
          )}

          <div className="grid grid-cols-3 gap-4">
            <div>
              <label className="block text-sm font-medium mb-1">
                Ngày bút toán
              </label>
              <input
                type="date"
                value={entryDate}
                onChange={(e) => setEntryDate(e.target.value)}
                className="w-full px-3 py-2 border border-gray-300 rounded-md text-sm"
              />
            </div>
            <div>
              <label className="block text-sm font-medium mb-1">
                Số chứng từ (tùy chọn)
              </label>
              <input
                type="text"
                value={reference}
                onChange={(e) => setReference(e.target.value)}
                placeholder="Để trống để tự sinh"
                className="w-full px-3 py-2 border border-gray-300 rounded-md text-sm"
              />
            </div>
          </div>

          <div>
            <label className="block text-sm font-medium mb-1">
              Diễn giải *
            </label>
            <textarea
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Mô tả nội dung bút toán"
              rows={2}
              className="w-full px-3 py-2 border border-gray-300 rounded-md text-sm resize-none"
            />
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-sm border-collapse">
              <thead>
                <tr className="bg-gray-50 border-b">
                  <th className="text-left p-2 font-medium">TK Nợ</th>
                  <th className="text-left p-2 font-medium">Số tiền Nợ</th>
                  <th className="text-left p-2 font-medium">TK Có</th>
                  <th className="text-left p-2 font-medium">Số tiền Có</th>
                  <th className="text-left p-2 font-medium">Tiền tệ</th>
                  <th className="w-8"></th>
                </tr>
              </thead>
              <tbody>
                {lines.map((line) => (
                  <tr key={line.id} className="border-b">
                    <td className="p-2">
                      <AccountCombobox
                        value={line.drAccountId}
                        onChange={(id) =>
                          handleLineChange(line.id, 'drAccountId', id)
                        }
                        label=""
                      />
                    </td>
                    <td className="p-2">
                      <input
                        type="number"
                        value={line.drAmount || ''}
                        onChange={(e) =>
                          handleLineChange(
                            line.id,
                            'drAmount',
                            parseFloat(e.target.value) || 0
                          )
                        }
                        className="w-full px-2 py-1 border border-gray-300 rounded text-right"
                      />
                    </td>
                    <td className="p-2">
                      <AccountCombobox
                        value={line.crAccountId}
                        onChange={(id) =>
                          handleLineChange(line.id, 'crAccountId', id)
                        }
                        label=""
                      />
                    </td>
                    <td className="p-2">
                      <input
                        type="number"
                        value={line.crAmount || ''}
                        onChange={(e) =>
                          handleLineChange(
                            line.id,
                            'crAmount',
                            parseFloat(e.target.value) || 0
                          )
                        }
                        className="w-full px-2 py-1 border border-gray-300 rounded text-right"
                      />
                    </td>
                    <td className="p-2">
                      <select
                        value={line.currency}
                        onChange={(e) =>
                          handleLineChange(line.id, 'currency', e.target.value)
                        }
                        className="w-full px-2 py-1 border border-gray-300 rounded text-sm"
                      >
                        <option>VND</option>
                        <option>USD</option>
                        <option>USDT</option>
                      </select>
                    </td>
                    <td className="p-2">
                      {lines.length > 1 && (
                        <button
                          onClick={() => handleRemoveLine(line.id)}
                          className="text-red-600 hover:bg-red-50 p-1 rounded"
                        >
                          ✕
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <button
            onClick={handleAddLine}
            className="text-blue-600 hover:text-blue-700 text-sm font-medium"
          >
            + Thêm dòng
          </button>

          <div
            className={`p-3 rounded border text-sm font-medium ${
              totals.isBalanced
                ? 'bg-green-50 border-green-200 text-green-700'
                : 'bg-red-50 border-red-200 text-red-700'
            }`}
          >
            Tổng Nợ: ₫{totals.totalDebit.toLocaleString('vi-VN')} • Tổng Có: ₫
            {totals.totalCredit.toLocaleString('vi-VN')}
            {!totals.isBalanced && (
              <span className="block mt-1">
                Lệch ₫{totals.diff.toLocaleString('vi-VN')} — Phải cân bằng
                trước khi lưu
              </span>
            )}
            {totals.isBalanced && <span className="block mt-1">✓ Cân bằng</span>}
          </div>
        </div>

        <div className="sticky bottom-0 bg-gray-50 border-t p-4 flex gap-2 justify-end">
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Hủy
          </Button>
          <Button
            onClick={handleSubmit}
            disabled={!isValid || mutation.isPending}
            className={!isValid ? 'opacity-50 cursor-not-allowed' : ''}
          >
            {mutation.isPending ? 'Đang lưu...' : 'Lưu bút toán'}
          </Button>
        </div>
      </div>
    </div>
  );
}
