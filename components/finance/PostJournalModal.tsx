
"use client";

import React from 'react';
import { useForm, useFieldArray, useWatch } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import * as z from 'zod';
import { usePostJournalEntry } from '@/hooks/useLedger';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter, DialogDescription } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { DatePicker } from '@/components/ui/datepicker';
import { Alert, AlertDescription } from '@/components/ui/alert';
import AccountCombobox from './AccountCombobox';

const journalEntrySchema = z.object({
    entryDate: z.date(),
    reference: z.string().optional(),
    description: z.string().min(1, "Description is required"),
    lines: z.array(z.object({
        debitAccountId: z.string().min(1),
        creditAccountId: z.string().min(1),
        amount: z.number().positive(),
        currency: z.string().min(1),
        note: z.string().optional(),
    })).min(1),
});

type JournalEntryForm = z.infer<typeof journalEntrySchema>;

export const PostJournalModal = ({ open, onOpenChange }: { open: boolean, onOpenChange: (open: boolean) => void }) => {
    const { register, handleSubmit, control, formState: { errors, isValid } } = useForm<JournalEntryForm>({
        resolver: zodResolver(journalEntrySchema),
        defaultValues: {
            entryDate: new Date(),
            lines: [{ debitAccountId: '', creditAccountId: '', amount: 0, currency: 'VND', note: '' }]
        }
    });
    const { fields, append, remove } = useFieldArray({ control, name: "lines" });
    const lines = useWatch({ control, name: "lines" });
    const postJournalEntry = usePostJournalEntry();

    const totalDebit = lines.reduce((sum, line) => sum + (line.amount || 0), 0);
    const totalCredit = totalDebit; // In this simplified form
    const isBalanced = true; // Always balanced in this structure

    const onSubmit = (data: JournalEntryForm) => {
        postJournalEntry.mutate(data, {
            onSuccess: () => {
                onOpenChange(false);
                // toast.success(...) would be here
            },
            onError: (error) => {
                // Show alert banner with error
            }
        });
    };

    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="max-w-3xl">
                <DialogHeader>
                    <DialogTitle>Nhập bút toán thủ công</DialogTitle>
                    <DialogDescription>Bút toán append-only — không thể chỉnh sửa sau khi lưu</DialogDescription>
                </DialogHeader>
                <form onSubmit={handleSubmit(onSubmit)}>
                    <div className="grid grid-cols-3 gap-4 mb-4">
                        <DatePicker date={useWatch({ control, name: 'entryDate' })} setDate={(date) => control.setValue('entryDate', date)} />
                        <Input placeholder="Số chứng từ (tự sinh)" {...register('reference')} />
                        <Textarea placeholder="Diễn giải" {...register('description')} className="col-span-3" />
                    </div>

                    <div>
                        {fields.map((field, index) => (
                            <div key={field.id} className="grid grid-cols-7 gap-2 mb-2 items-center">
                                <AccountCombobox label="TK Nợ" value={lines[index]?.debitAccountId} onChange={(val) => control.setValue(`lines.${index}.debitAccountId`, val)} />
                                <span>Debit Acc Name</span>
                                <Input type="number" placeholder="Số tiền" {...register(`lines.${index}.amount`, { valueAsNumber: true })} />
                                <AccountCombobox label="TK Có" value={lines[index]?.creditAccountId} onChange={(val) => control.setValue(`lines.${index}.creditAccountId`, val)} />
                                <span>Credit Acc Name</span>
                                <Input value="VND" disabled />
                                <div className="flex items-center">
                                    <Input placeholder="Ghi chú" {...register(`lines.${index}.note`)} />
                                    {fields.length > 1 && <Button type="button" variant="ghost" size="icon" onClick={() => remove(index)}>✕</Button>}
                                </div>
                            </div>
                        ))}
                        <Button type="button" variant="outline" onClick={() => append({ debitAccountId: '', creditAccountId: '', amount: 0, currency: 'VND', note: '' })}>+ Thêm dòng</Button>
                    </div>

                    <div className="sticky bottom-0 bg-white py-4 mt-4 border-t">
                        <div className="flex justify-between items-center">
                            <span>Tổng Nợ: {totalDebit}</span>
                            <span>Tổng Có: {totalCredit}</span>
                            <span className={isBalanced ? 'text-green-500' : 'text-red-500'}>
                                {isBalanced ? '✓ Cân bằng' : 'Lệch'}
                            </span>
                        </div>
                    </div>

                    {postJournalEntry.error && (
                        <Alert variant="destructive" className="mt-4">
                            <AlertDescription>{postJournalEntry.error.message}</AlertDescription>
                        </Alert>
                    )}

                    <DialogFooter className="mt-4">
                        <Button type="submit" disabled={!isValid || !isBalanced || postJournalEntry.isPending}>
                            {postJournalEntry.isPending ? 'Đang lưu...' : 'Lưu bút toán'}
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
};

export default PostJournalModal;
