"use client";

import { Briefcase } from "lucide-react";

export default function CaseManagementPage() {
  return (
    <>
      <div className="px-5 pt-4 pb-3 border-b border-cfo-border flex items-center gap-3 flex-shrink-0">
        <div>
          <div className="font-display text-[16px] font-medium text-cfo-text0">Case Management</div>
          <div className="text-[11px] text-cfo-text2 mt-0.5">Quản lý các vụ việc AML — theo dõi tiến độ điều tra</div>
        </div>
      </div>
      <div className="px-5 py-6 flex-1 flex items-center justify-center">
        <div className="text-center">
          <Briefcase size={48} className="text-cfo-text2 mx-auto mb-4 opacity-40" />
          <div className="text-[14px] text-cfo-text1 font-medium mb-1">Case Management</div>
          <div className="text-[12px] text-cfo-text2 max-w-md">Quản lý các vụ việc AML — theo dõi tiến độ điều tra</div>
        </div>
      </div>
    </>
  );
}
