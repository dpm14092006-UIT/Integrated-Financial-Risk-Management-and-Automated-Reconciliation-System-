
"use client";

import React, { useState, useMemo } from 'react';
import Link from 'next/link';
import { useAccountStatement } from '@/hooks/useLedger';
import { Button } from '@/components/ui/button';
import { DateRangePicker } from '@/components/ui/daterangepicker';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Pagination, PaginationContent, PaginationItem, PaginationLink, PaginationNext, PaginationPrevious } from "@/components/ui/pagination";
import { DateRange } from 'react-day-picker';

// Mock data
const mockStatement = {
    openingBalance: 1000,
    entries: [
        { date: '2023-10-01', document: 'INV-001', description: 'Invoice #1', debit: 500, credit: 0 },
        { date: '2023-10-05', document: 'PAY-001', description: 'Payment for INV-001', debit: 0, credit: 500 },
        { date: '2023-10-10', document: 'INV-002', description: 'Invoice #2', debit: 1200, credit: 0 },
        { date: '2023-10-15', document: 'JRN-001', description: 'Adjustment', debit: 0, credit: 100 },
    ],
    closingBalance: 2100,
    totalDebit: 1700,
    totalCredit: 600,
};

const mockJournalEntry = {
    date: '2023-10-10',
    ref: 'INV-002',
    createdBy: 'user@example.com',
    lines: [
        { accountCode: '131', accountName: 'Merchant Receivable', debit: 1200, credit: 0 },
        { accountCode: '511', accountName: 'Doanh thu bán hàng', debit: 0, credit: 1200 },
    ]
}


export const AccountStatementView = ({ accountId }: { accountId: string }) => {
    const [dateRange, setDateRange] = useState<DateRange | undefined>({
        from: new Date(2023, 9, 1),
        to: new Date(2023, 9, 31),
    });

    const { data, isLoading } = useAccountStatement(
        accountId,
        dateRange?.from?.toISOString().split('T')[0] || '',
        dateRange?.to?.toISOString().split('T')[0] || ''
    );

    const statementData = useMemo(() => {
        let runningBalance = mockStatement.openingBalance;
        const entriesWithBalance = mockStatement.entries.map(entry => {
            runningBalance += entry.debit - entry.credit;
            return { ...entry, runningBalance };
        });
        return { ...mockStatement, entries: entriesWithBalance };
    }, [mockStatement]);


    return (
        <div className="p-4">
            <div className="mb-4">
                <Link href="/finance/master-data/trial-balance">Master data</Link> &gt;
                <Link href="/finance/master-data/trial-balance">Trial balance</Link> &gt;
                <span>{accountId} Account Name</span>
            </div>

            <div className="flex justify-between items-center mb-4">
                <h1 className="text-2xl font-bold">Account Statement: {accountId}</h1>
                <div className="flex items-center space-x-2">
                    <DateRangePicker date={dateRange} setDate={setDateRange} />
                    <Button>Refetch</Button>
                </div>
            </div>

            <Card className="mb-4 w-fit">
                <CardHeader><CardTitle>Opening Balance</CardTitle></CardHeader>
                <CardContent>{statementData.openingBalance}</CardContent>
            </Card>

            <Sheet>
                <Table>
                    <TableHeader>
                        <TableRow>
                            <TableHead>Ngày</TableHead>
                            <TableHead>Chứng từ</TableHead>
                            <TableHead>Diễn giải</TableHead>
                            <TableHead>Nợ</TableHead>
                            <TableHead>Có</TableHead>
                            <TableHead>Số dư lũy kế</TableHead>
                        </TableRow>
                    </TableHeader>
                    <TableBody>
                        {statementData.entries.map((entry, index) => (
                            <SheetTrigger asChild key={index}>
                                <TableRow className="cursor-pointer">
                                    <TableCell>{entry.date}</TableCell>
                                    <TableCell>{entry.document}</TableCell>
                                    <TableCell>{entry.description}</TableCell>
                                    <TableCell>{entry.debit}</TableCell>
                                    <TableCell>{entry.credit}</TableCell>
                                    <TableCell className={entry.runningBalance < 0 ? 'text-red-500' : ''}>
                                        {entry.runningBalance}
                                    </TableCell>
                                </TableRow>
                            </SheetTrigger>
                        ))}
                    </TableBody>
                </Table>
                <SheetContent className="w-[600px] sm:w-[800px]">
                    <SheetHeader>
                        <SheetTitle>Journal Entry Details</SheetTitle>
                    </SheetHeader>
                    <div className="mt-4">
                        <p><strong>Date:</strong> {mockJournalEntry.date}</p>
                        <p><strong>Reference:</strong> {mockJournalEntry.ref}</p>
                        <p><strong>Created By:</strong> {mockJournalEntry.createdBy}</p>
                        <Table className="mt-4">
                            <TableHeader>
                                <TableRow>
                                    <TableHead>Account</TableHead>
                                    <TableHead>Debit</TableHead>
                                    <TableHead>Credit</TableHead>
                                </TableRow>
                            </TableHeader>
                            <TableBody>
                                {mockJournalEntry.lines.map((line, i) => (
                                    <TableRow key={i}>
                                        <TableCell>{line.accountCode} - {line.accountName}</TableCell>
                                        <TableCell>{line.debit || ''}</TableCell>
                                        <TableCell>{line.credit || ''}</TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    </div>
                </SheetContent>
            </Sheet>

            <div className="flex justify-between items-center mt-4">
                <div className="flex space-x-4">
                    <span><strong>Closing Balance:</strong> {statementData.closingBalance}</span>
                    <span><strong>Total Debit:</strong> {statementData.totalDebit}</span>
                    <span><strong>Total Credit:</strong> {statementData.totalCredit}</span>
                </div>
                <Pagination>
                    <PaginationContent>
                        <PaginationItem><PaginationPrevious href="#" /></PaginationItem>
                        <PaginationItem><PaginationLink href="#">1</PaginationLink></PaginationItem>
                        <PaginationItem><PaginationNext href="#" /></PaginationItem>
                    </PaginationContent>
                </Pagination>
            </div>
        </div>
    );
};
