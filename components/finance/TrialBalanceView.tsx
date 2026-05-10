
"use client";

import React, { useState } from 'react';
import { useRouter } from 'next/navigation';
import { useTrialBalance } from '@/hooks/useLedger';
import { Button } from '@/components/ui/button';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { DatePicker } from '@/components/ui/datepicker';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ChevronDown, ChevronRight, AlertTriangle } from 'lucide-react';

// Mock data for demonstration until API is ready
const mockData = {
    ASSET: [
        { code: '111', name: 'Tiền mặt', type: 'ASSET', debit: 1000, credit: 0, balance: 1000 },
        { code: '131', name: 'Merchant Receivable', type: 'ASSET', debit: 2000, credit: 500, balance: 1500 },
        { code: '1121', name: 'Float account 1', type: 'ASSET', debit: 100, credit: 200, balance: -100 },
    ],
    LIABILITY: [
        { code: '331', name: 'Merchant Payable', type: 'LIABILITY', debit: 500, credit: 0, balance: 500 },
    ],
    EQUITY: [
        { code: '411', name: 'Vốn đầu tư của chủ sở hữu', type: 'EQUITY', debit: 0, credit: 2500, balance: -2500 },
    ],
    REVENUE: [
        { code: '511', name: 'Doanh thu bán hàng', type: 'REVENUE', debit: 0, credit: 1000, balance: -1000 },
    ],
};

type Account = {
    code: string;
    name: string;
    type: string;
    debit: number;
    credit: number;
    balance: number;
};

const accountTypes = ['ASSET', 'LIABILITY', 'EQUITY', 'REVENUE'];


export const TrialBalanceView = () => {
    const [asOf, setAsOf] = useState(new Date());
    const [currency, setCurrency] = useState('VND');
    const [expanded, setExpanded] = useState<Record<string, boolean>>({ ASSET: true, LIABILITY: true, EQUITY: true, REVENUE: true });
    const router = useRouter();


    const { data, isLoading, refetch } = useTrialBalance(asOf.toISOString().split('T')[0], currency);

    const handleRefetch = () => {
        refetch();
    };

    const toggleExpand = (type: string) => {
        setExpanded(prev => ({ ...prev, [type]: !prev[type] }));
    }

    const summary = {
        totalAssets: 3000,
        totalLiabilities: -500,
        equity: -2500,
        isBalanced: true,
        balanceDiff: 0,
    };

    const getBalanceColor = (account: Account) => {
        if (account.type === 'ASSET' && account.balance < 0) return 'text-red-500';
        if (account.type === 'LIABILITY' && account.balance > 0) return 'text-orange-500';
        if (account.type === 'REVENUE' && account.balance > 0) return 'text-orange-500';
        return '';
    }

    const getRowHighlight = (account: Account) => {
        if (account.code === '331' && account.balance > 0) return 'bg-yellow-100';
        if (account.code === '131' && account.balance > 0) return 'bg-yellow-100'; // Assuming logic for > 30 days is handled elsewhere
        if (['1121', '1122', '1123'].includes(account.code) && account.balance < 0) return 'bg-yellow-100';
        return '';
    }


    return (
        <div className="p-4">
            <h1 className="text-2xl font-bold mb-4">Trial Balance</h1>

            <div className="flex items-center space-x-4 mb-4">
                <DatePicker date={asOf} setDate={setAsOf} />
                <Select value={currency} onValueChange={setCurrency}>
                    <SelectTrigger className="w-[120px]">
                        <SelectValue placeholder="Currency" />
                    </SelectTrigger>
                    <SelectContent>
                        <SelectItem value="VND">VND</SelectItem>
                        <SelectItem value="USD">USD</SelectItem>
                        <SelectItem value="USDT">USDT</SelectItem>
                    </SelectContent>
                </Select>
                <Button onClick={handleRefetch}>Tính lại</Button>
                <Button variant="outline">Export Excel</Button>
            </div>

            <div className="grid grid-cols-4 gap-4 mb-4">
                <Card>
                    <CardHeader><CardTitle>Tổng tài sản</CardTitle></CardHeader>
                    <CardContent>{summary.totalAssets}</CardContent>
                </Card>
                <Card>
                    <CardHeader><CardTitle>Tổng nợ phải trả</CardTitle></CardHeader>
                    <CardContent>{summary.totalLiabilities}</CardContent>
                </Card>
                <Card>
                    <CardHeader><CardTitle>Vốn chủ sở hữu</CardTitle></CardHeader>
                    <CardContent>{summary.equity}</CardContent>
                </Card>
                <Card>
                    <CardHeader><CardTitle>Trạng thái</CardTitle></CardHeader>
                    <CardContent className={summary.isBalanced ? 'text-green-500' : 'text-red-500'}>
                        {summary.isBalanced ? '✓ Cân bằng' : `✗ Lệch ${summary.balanceDiff}`}
                    </CardContent>
                </Card>
            </div>

            <Table>
                <TableHeader>
                    <TableRow>
                        <TableHead>Mã TK</TableHead>
                        <TableHead>Tên tài khoản</TableHead>
                        <TableHead>Loại</TableHead>
                        <TableHead>Phát sinh Nợ</TableHead>
                        <TableHead>Phát sinh Có</TableHead>
                        <TableHead>Số dư cuối</TableHead>
                    </TableRow>
                </TableHeader>
                <TableBody>
                    {accountTypes.map(type => (
                        <React.Fragment key={type}>
                            <TableRow onClick={() => toggleExpand(type)} className="bg-gray-100 cursor-pointer">
                                <TableCell colSpan={6} className="font-bold">
                                    <div className="flex items-center">
                                        {expanded[type] ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
                                        <span className="ml-2">{type}</span>
                                    </div>
                                </TableCell>
                            </TableRow>
                            {expanded[type] && mockData[type as keyof typeof mockData].map(account => (
                                <TableRow
                                    key={account.code}
                                    onClick={() => router.push(`/finance/master-data/account-statement/${account.code}`)}
                                    className={`cursor-pointer ${getRowHighlight(account)}`}
                                >
                                    <TableCell>{account.code}</TableCell>
                                    <TableCell>{account.name}</TableCell>
                                    <TableCell>{account.type}</TableCell>
                                    <TableCell>{account.debit}</TableCell>
                                    <TableCell>{account.credit}</TableCell>
                                    <TableCell className={getBalanceColor(account)}>
                                        <div className="flex items-center">
                                            {getRowHighlight(account) && <AlertTriangle size={16} className="mr-2 text-yellow-600" />}
                                            {account.balance}
                                        </div>
                                    </TableCell>
                                </TableRow>
                            ))}
                             <TableRow className="bg-gray-50">
                                <TableCell colSpan={3} className="font-bold text-right">Subtotal {type}</TableCell>
                                <TableCell className="font-bold">{mockData[type as keyof typeof mockData].reduce((acc, a) => acc + a.debit, 0)}</TableCell>
                                <TableCell className="font-bold">{mockData[type as keyof typeof mockData].reduce((acc, a) => acc + a.credit, 0)}</TableCell>
                                <TableCell className="font-bold">{mockData[type as keyof typeof mockData].reduce((acc, a) => acc + a.balance, 0)}</TableCell>
                            </TableRow>
                        </React.Fragment>
                    ))}
                </TableBody>
            </Table>
        </div>
    );
};
