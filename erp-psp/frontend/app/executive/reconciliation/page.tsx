"use client";

import { GitMerge } from "lucide-react";

export default function ReconPage() {
  return (
    <>
      <div className="px-5 pt-4 pb-3 border-b border-cfo-border flex items-center gap-3 flex-shrink-0">
        <div>
          <div className="font-display text-[16px] font-medium text-cfo-text0">Reconciliation</div>
          <div className="text-[11px] text-cfo-text2 mt-0.5">Đối soát giao dịch giữa các hệ thống</div>
        </div>
      </div>
      <div className="px-5 py-6 flex-1 flex items-center justify-center">
        <div className="text-center">
          <GitMerge size={48} className="text-cfo-text2 mx-auto mb-4 opacity-40" />
          <div className="text-[14px] text-cfo-text1 font-medium mb-1">Reconciliation</div>
          <div className="text-[12px] text-cfo-text2 max-w-md">Đối soát giao dịch giữa các hệ thống</div>
        </div>
      </div>
    </>
  );
}
