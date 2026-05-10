
"use client";

import React, { useState } from 'react';
import Link from 'next/link';
import { Button } from '@/components/ui/button';
import PostJournalModal from './finance/PostJournalModal';

const Sidebar = () => {
    const [isModalOpen, setIsModalOpen] = useState(false);

    return (
        <>
            <aside className="p-4 border-r">
                <nav>
                    <h2 className="font-bold mb-4">Finance</h2>
                    <ul>
                        <li className="mb-2">
                            <Link href="/finance/master-data/trial-balance">
                                <Button variant="ghost" className="w-full justify-start">Trial Balance</Button>
                            </Link>
                        </li>
                        {/* Account statement is navigated to from trial balance */}
                    </ul>
                    <div className="mt-4">
                        <Button onClick={() => setIsModalOpen(true)} className="w-full">
                            Bút toán thủ công
                        </Button>
                    </div>
                </nav>
            </aside>
            <PostJournalModal open={isModalOpen} onOpenChange={setIsModalOpen} />
        </>
    );
};

export default Sidebar;
