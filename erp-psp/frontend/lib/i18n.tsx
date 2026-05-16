"use client";

import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

export type Locale = "vi" | "en";

const STORAGE_KEY = "sentinel:locale";

const DICTIONARY = {
  vi: {
    language: "Ngôn ngữ",
    vietnamese: "Tiếng Việt",
    english: "English",
    financeRole: "Kế toán viên",
    cfoRole: "Giám đốc tài chính",
    overview: "Tổng quan",
    dashboard: "Dashboard",
    worklist: "Worklist",
    partialMatch: "Khớp 1 phần",
    matched: "Đã khớp",
    manualMatch: "Khớp thủ công",
    financeRecon: "Tài chính · Đối soát",
    generalLedger: "Sổ cái · GL",
    journalEntries: "Bút toán",
    chartOfAccounts: "Cây tài khoản",
    fixedAssets: "Tài sản cố định",
    fiscalPeriods: "Kỳ kế toán",
    arApTreasury: "AR · AP · Ngân quỹ",
    accountsReceivable: "Phải thu (AR)",
    accountsPayable: "Phải trả (AP)",
    cash: "Ngân quỹ · Cash",
    fx: "Tỉ giá · FX",
    input: "Nhập · Đầu vào",
    importStatement: "Import sao kê",
    importTransactions: "Import giao dịch",
    riskControls: "Kiểm soát rủi ro",
    mediumReview: "Xét duyệt MEDIUM",
    amlCompliance: "AML & Tuân thủ",
    preScreening: "Pre-Screening",
    riskScoring: "Risk Scoring",
    caseManagement: "Case Management",
    sarCtrReports: "SAR/CTR Reports",
    operations: "Vận hành",
    transactionMonitor: "Transaction Monitor",
    reviewArchive: "Kho review",
    reconciliation: "Reconciliation",
    settlement: "Settlement",
    administration: "Quản trị",
    userManagement: "User Management",
    auditLog: "Audit Log",
    systemConfig: "System Config",
    modelManagement: "Quản trị mô hình",
    mlModels: "ML Models",
    trainingHistory: "Training History",
    featureExplorer: "Feature Explorer",
    system: "Hệ thống",
    imported: "imported",
  },
  en: {
    language: "Language",
    vietnamese: "Tiếng Việt",
    english: "English",
    financeRole: "Finance user",
    cfoRole: "Chief Financial Officer",
    overview: "Overview",
    dashboard: "Dashboard",
    worklist: "Worklist",
    partialMatch: "Partial Match",
    matched: "Matched",
    manualMatch: "Manual Match",
    financeRecon: "Finance · Reconciliation",
    generalLedger: "General Ledger · GL",
    journalEntries: "Journal Entries",
    chartOfAccounts: "Chart of Accounts",
    fixedAssets: "Fixed Assets",
    fiscalPeriods: "Fiscal Periods",
    arApTreasury: "AR · AP · Treasury",
    accountsReceivable: "Accounts Receivable (AR)",
    accountsPayable: "Accounts Payable (AP)",
    cash: "Cash Management",
    fx: "FX Rates",
    input: "Input · Imports",
    importStatement: "Import Bank Statement",
    importTransactions: "Import Transactions",
    riskControls: "Risk Controls",
    mediumReview: "MEDIUM Review",
    amlCompliance: "AML & Compliance",
    preScreening: "Pre-Screening",
    riskScoring: "Risk Scoring",
    caseManagement: "Case Management",
    sarCtrReports: "SAR/CTR Reports",
    operations: "Operations",
    transactionMonitor: "Transaction Monitor",
    reviewArchive: "Review Archive",
    reconciliation: "Reconciliation",
    settlement: "Settlement",
    administration: "Administration",
    userManagement: "User Management",
    auditLog: "Audit Log",
    systemConfig: "System Config",
    modelManagement: "Model Management",
    mlModels: "ML Models",
    trainingHistory: "Training History",
    featureExplorer: "Feature Explorer",
    system: "System",
    imported: "imported",
  },
} as const;

type DictionaryKey = keyof typeof DICTIONARY.vi;

interface LanguageContextValue {
  locale: Locale;
  setLocale: (locale: Locale) => void;
  toggleLocale: () => void;
  t: (key: DictionaryKey) => string;
  formatDate: (value: Date | string | number, options?: Intl.DateTimeFormatOptions) => string;
  formatNumber: (value: number, options?: Intl.NumberFormatOptions) => string;
}

const LanguageContext = createContext<LanguageContextValue | null>(null);

export function LanguageProvider({ children }: { children: React.ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>("vi");

  useEffect(() => {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved === "vi" || saved === "en") setLocaleState(saved);
  }, []);

  const setLocale = useCallback((nextLocale: Locale) => {
    setLocaleState(nextLocale);
    window.localStorage.setItem(STORAGE_KEY, nextLocale);
    document.documentElement.lang = nextLocale === "vi" ? "vi-VN" : "en-US";
  }, []);

  useEffect(() => {
    document.documentElement.lang = locale === "vi" ? "vi-VN" : "en-US";
  }, [locale]);

  const value = useMemo<LanguageContextValue>(() => {
    const intlLocale = locale === "vi" ? "vi-VN" : "en-US";
    return {
      locale,
      setLocale,
      toggleLocale: () => setLocale(locale === "vi" ? "en" : "vi"),
      t: (key) => DICTIONARY[locale][key] ?? key,
      formatDate: (value, options) => new Intl.DateTimeFormat(intlLocale, options).format(new Date(value)),
      formatNumber: (value, options) => new Intl.NumberFormat(intlLocale, options).format(value),
    };
  }, [locale, setLocale]);

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>;
}

export function useLanguage() {
  const context = useContext(LanguageContext);
  if (!context) throw new Error("useLanguage must be used inside LanguageProvider");
  return context;
}
