
"use client";

import React, { useState, useMemo } from 'react';
import { useDebounce } from 'use-debounce';
import { useChartOfAccounts } from '@/hooks/useLedger';
import { Button } from "@/components/ui/button";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { ChevronsUpDown } from "lucide-react";

// Mock data
const mockAccounts = [
    { id: '1', code: '111', name: 'Tiền mặt', account_type: 'ASSET' },
    { id: '2', code: '131', name: 'Merchant Receivable', account_type: 'ASSET' },
    { id: '3', code: '331', name: 'Merchant Payable', account_type: 'LIABILITY' },
    { id: '4', code: '411', name: 'Vốn đầu tư', account_type: 'EQUITY' },
    { id: '5', code: '511', name: 'Doanh thu', account_type: 'REVENUE' },
];

interface AccountComboboxProps {
    value: string | null;
    onChange: (accountId: string) => void;
    label: string;
}

const AccountCombobox = ({ value, onChange, label }: AccountComboboxProps) => {
    const [open, setOpen] = useState(false);
    const [search, setSearch] = useState('');
    const [debouncedSearch] = useDebounce(search, 200);

    // const { data: accounts, isLoading } = useChartOfAccounts();
    const accounts = mockAccounts; // Using mock data

    const filteredAccounts = useMemo(() => {
        if (!accounts) return {};
        const lowercasedSearch = debouncedSearch.toLowerCase();
        const filtered = accounts.filter(acc =>
            acc.code.toLowerCase().includes(lowercasedSearch) ||
            acc.name.toLowerCase().includes(lowercasedSearch)
        );

        return filtered.reduce((groups, acc) => {
            const type = acc.account_type;
            if (!groups[type]) {
                groups[type] = [];
            }
            groups[type].push(acc);
            return groups;
        }, {} as Record<string, typeof accounts>);

    }, [accounts, debouncedSearch]);

    const selectedAccount = accounts?.find(acc => acc.id === value);

    return (
        <Popover open={open} onOpenChange={setOpen}>
            <PopoverTrigger asChild>
                <Button
                    variant="outline"
                    role="combobox"
                    aria-expanded={open}
                    className="w-full justify-between"
                >
                    {selectedAccount ? `${selectedAccount.code} - ${selectedAccount.name}` : `Select ${label}...`}
                    <ChevronsUpDown className="ml-2 h-4 w-4 shrink-0 opacity-50" />
                </Button>
            </PopoverTrigger>
            <PopoverContent className="w-[300px] p-0">
                <Command>
                    <CommandInput placeholder="Search account..." value={search} onValueChange={setSearch} />
                    <CommandList>
                        <CommandEmpty>No account found.</CommandEmpty>
                        {Object.entries(filteredAccounts).map(([type, accs]) => (
                            <CommandGroup key={type} heading={type}>
                                {accs.map(acc => (
                                    <CommandItem
                                        key={acc.id}
                                        value={acc.id}
                                        onSelect={(currentValue) => {
                                            onChange(currentValue === value ? '' : currentValue);
                                            setOpen(false);
                                        }}
                                    >
                                        {acc.code} - {acc.name}
                                    </CommandItem>
                                ))}
                            </CommandGroup>
                        ))}
                    </CommandList>
                </Command>
            </PopoverContent>
        </Popover>
    );
};

export default AccountCombobox;
