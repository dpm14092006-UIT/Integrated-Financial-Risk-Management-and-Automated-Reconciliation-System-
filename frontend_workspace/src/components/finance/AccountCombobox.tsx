'use client';

import { useState, useMemo, useCallback, useEffect } from 'react';
import { Check, ChevronsUpDown } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { useChartOfAccounts } from '@/hooks/useLedger';
import { useDebounce } from '@/hooks/useDebounce';

interface AccountComboboxProps {
  value: string | null;
  onChange: (accountId: string) => void;
  label: string;
}

export function AccountCombobox({
  value,
  onChange,
  label,
}: AccountComboboxProps) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState('');
  const debouncedSearch = useDebounce(search, 200);
  const { data: accounts = [], isLoading } = useChartOfAccounts();

  const selectedAccount = useMemo(
    () => accounts.find((a) => a.id === value),
    [accounts, value]
  );

  const filtered = useMemo(() => {
    if (!debouncedSearch) return accounts;
    const q = debouncedSearch.toLowerCase();
    return accounts.filter(
      (a) => a.code.toLowerCase().includes(q) || a.name.toLowerCase().includes(q)
    );
  }, [accounts, debouncedSearch]);

  const grouped = useMemo(() => {
    const groups: Record<string, typeof accounts> = {};
    filtered.forEach((a) => {
      if (!groups[a.type]) groups[a.type] = [];
      groups[a.type].push(a);
    });
    return groups;
  }, [filtered]);

  const handleSelect = useCallback(
    (accountId: string) => {
      onChange(accountId);
      setOpen(false);
      setSearch('');
    },
    [onChange]
  );

  return (
    <div className="flex flex-col gap-2">
      <label className="text-sm font-medium">{label}</label>
      <div className="relative">
        <Button
          variant="outline"
          role="combobox"
          onClick={() => setOpen(!open)}
          className="w-full justify-between"
          disabled={isLoading}
        >
          {selectedAccount
            ? `${selectedAccount.code} — ${selectedAccount.name}`
            : 'Chọn tài khoản...'}
          <ChevronsUpDown className="ml-2 h-4 w-4 shrink-0 opacity-50" />
        </Button>

        {open && (
          <div className="absolute top-full z-50 w-full mt-2 bg-white border border-gray-200 rounded-md shadow-lg">
            <input
              type="text"
              placeholder="Gõ mã hoặc tên..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full px-3 py-2 border-b border-gray-200 text-sm focus:outline-none"
            />

            <div className="max-h-60 overflow-y-auto">
              {filtered.length === 0 ? (
                <div className="px-3 py-2 text-sm text-gray-500">
                  Không tìm thấy tài khoản
                </div>
              ) : (
                Object.entries(grouped).map(([type, items]) => (
                  <div key={type}>
                    <div className="px-3 py-2 text-xs font-semibold text-gray-600 bg-gray-50">
                      {type}
                    </div>
                    {items.map((account) => (
                      <button
                        key={account.id}
                        onClick={() => handleSelect(account.id)}
                        className="w-full text-left px-3 py-2 text-sm hover:bg-gray-100 flex items-center justify-between"
                      >
                        <span>
                          {account.code} — {account.name}
                        </span>
                        {value === account.id && (
                          <Check className="h-4 w-4 text-green-600" />
                        )}
                      </button>
                    ))}
                  </div>
                ))
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
