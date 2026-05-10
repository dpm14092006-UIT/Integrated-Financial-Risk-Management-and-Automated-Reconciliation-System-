# Phase 5-C Implementation Guide: Ledger & Journal Management

## 📋 Overview

Phase 5-C introduces three critical accounting screens for managing general ledger operations:

1. **Trial Balance** (`/finance/master-data/trial-balance`) — End-of-period balance snapshot
2. **Account Statement** (`/finance/master-data/account-statement/:accountId`) — Detailed ledger with running balance
3. **Post Journal Modal** — Manual journal entry input with double-entry validation

---

## 🏗️ Components Created

### Pages

#### 1. Trial Balance Page
**Path:** `src/app/(workspace_accounting)/finance/master-data/trial-balance/page.tsx`

**Features:**
- Date picker for "as of" date (default: today)
- Currency selector: VND / USD / USDT
- Summary metrics: Total Assets, Total Liabilities, Equity, Balance Status
- Expandable account type grouping (ASSET, LIABILITY, EQUITY, REVENUE, EXPENSE)
- Color-coded abnormal balances (ASSET with CREDIT balance, etc.)
- PSP-specific warnings for accounts 331, 131, 1121/1122/1123
- Click row → navigate to Account Statement
- Export Excel button

**State Management:**
- Uses `useTrialBalance()` hook with React Query
- Expandable groups tracked in local state

---

#### 2. Account Statement Page
**Path:** `src/app/(workspace_accounting)/finance/master-data/account-statement/[accountId]/page.tsx`

**Features:**
- Breadcrumb navigation
- Date range filter (from_date / to_date)
- Opening balance card
- Paginated ledger table (50 rows/page)
  - Columns: Date, Reference, Description, Debit, Credit, Running Balance
  - Running balance color-coded (red if negative)
  - Click row → side panel with full journal entry details
- Closing balance footer with totals

**Client-Side Calculation:**
```typescript
runningBalance = openingBalance + cumulative(debit - credit)
```

---

#### 3. Post Journal Modal
**Path:** `src/components/finance/PostJournalModal.tsx`

**Features:**
- Metadata: Entry date (default: today), Reference (auto-generated if blank), Description
- Dynamic lines table with DR/CR account pairs
- Real-time double-entry validation
  - Status bar: "Total Debit: ₫X | Total Credit: ₫Y"
  - If imbalanced: "Lệch ₫{diff}" (red)
  - If balanced: "✓ Cân bằng" (green)
- Add/remove line buttons
- Submit disabled until balanced
- Success toast → refetch trial-balance & account-statement queries
- Error banner (no toast) on 400 errors

---

### Components

#### 1. AccountCombobox
**Path:** `src/components/finance/AccountCombobox.tsx`

**Features:**
- Shadcn-style combobox with Command + Popover
- Real-time search (debounced 200ms) on code + name
- Grouped by AccountType
- Selected display: "{code} — {name}"
- Keyboard navigable

---

#### 2. PostJournalModal
Already described above in Pages section.

---

### Hooks

#### 1. useLedger.ts
**Path:** `src/hooks/useLedger.ts`

**Exports:**

```typescript
// Query for trial balance
useTrialBalance(asOf: string, currency: string)
  GET /api/v1/trial-balance?as_of={asOf}&currency={currency}
  Stale time: 60s

// Query for account statement
useAccountStatement(accountId: string, fromDate: string, toDate: string)
  GET /api/v1/accounts/{accountId}/statement?from_date=...&to_date=...
  Stale time: 30s

// Query for chart of accounts (for combobox)
useChartOfAccounts()
  GET /api/v1/accounts
  Stale time: 300s

// Mutation for posting journal entry
usePostJournalEntry()
  POST /api/v1/journal-entries
  On success: invalidates ["trial-balance", "account-statement"]
  On error: throws with message
```

---

#### 2. useDebounce.ts
**Path:** `src/hooks/useDebounce.ts`

Utility hook for debounced search in AccountCombobox (200ms delay).

---

#### 3. useToast.ts
**Path:** `src/hooks/useToast.ts`

Simple toast notification system with success/error/info types.

---

## 📡 Required Backend API Endpoints

### 1. GET /api/v1/trial-balance
**Query Parameters:**
```
as_of: string (YYYY-MM-DD)
currency: string (VND | USD | USDT)
```

**Response:**
```json
{
  "asOf": "2026-05-09",
  "currency": "VND",
  "items": [
    {
      "accountId": "uuid",
      "code": "101",
      "name": "Cash",
      "type": "ASSET",
      "debitAmount": 1000000,
      "creditAmount": 0,
      "balance": 1000000,
      "balanceType": "DEBIT"
    }
  ],
  "totalDebit": 5000000,
  "totalCredit": 5000000,
  "totalAssets": 3000000,
  "totalLiabilities": 2000000,
  "totalEquity": 1000000,
  "isBalanced": true,
  "imbalanceAmount": 0
}
```

---

### 2. GET /api/v1/trial-balance/export
**Query Parameters:**
```
as_of: string (YYYY-MM-DD)
currency: string
```

**Response:** Binary XLSX file (download)

---

### 3. GET /api/v1/accounts/{accountId}/statement
**Query Parameters:**
```
from_date: string (YYYY-MM-DD)
to_date: string (YYYY-MM-DD)
```

**Response:**
```json
{
  "accountId": "uuid",
  "code": "101",
  "name": "Cash",
  "openingBalance": 500000,
  "closingBalance": 1000000,
  "fromDate": "2026-05-01",
  "toDate": "2026-05-09",
  "totalDebit": 1000000,
  "totalCredit": 500000,
  "lines": [
    {
      "entryId": "uuid",
      "entryDate": "2026-05-01",
      "reference": "JE-001",
      "description": "Opening balance",
      "debit": 500000,
      "credit": 0,
      "balance": 500000
    }
  ]
}
```

---

### 4. GET /api/v1/accounts
**Response:**
```json
[
  {
    "id": "uuid",
    "code": "101",
    "name": "Cash",
    "type": "ASSET"
  }
]
```

---

### 5. POST /api/v1/journal-entries
**Request Body:**
```json
{
  "entryDate": "2026-05-09",
  "reference": "MAN-20260509-001",
  "description": "Adjustment for FX revaluation",
  "lines": [
    {
      "accountId": "uuid",
      "debit": 1000000,
      "credit": 0,
      "currency": "VND",
      "note": "Optional note"
    },
    {
      "accountId": "uuid2",
      "debit": 0,
      "credit": 1000000,
      "currency": "VND",
      "note": "Optional note"
    }
  ]
}
```

**Success Response (201):**
```json
{
  "entryId": "uuid",
  "reference": "MAN-20260509-001",
  "message": "Journal entry posted successfully"
}
```

**Error Response (400):**
```json
{
  "message": "Debit 1,000,000 ≠ Credit 900,000 — must be balanced"
}
```

---

## 🔗 Navigation Updates

**Updated Sidebar** (`src/components/layout/Sidebar.tsx`):
- Added links: Trial Balance, Account Statement
- Added button: "+ Bút toán thủ công" → opens PostJournalModal

---

## ⚙️ UI Component Updates

**Button Component** (`src/components/ui/Button.tsx`):
- Added `variant` prop: "default" | "outline" | "ghost"
- Now supports children + label
- Disabled state styling

**ToastContainer** (`src/components/ui/ToastContainer.tsx`):
- New component for toast notifications
- Add to root layout for toast support

---

## 🔄 Data Flow

### Trial Balance Flow
```
User visits /finance/master-data/trial-balance
  ↓
useTrialBalance() fetches via React Query
  ↓
Data grouped by AccountType locally
  ↓
Render table with expandable groups
  ↓
Click row → navigate to Account Statement
```

### Account Statement Flow
```
User clicks account from Trial Balance
  ↓
Route to /finance/master-data/account-statement/{accountId}
  ↓
useAccountStatement() with date range
  ↓
Calculate running balance client-side
  ↓
Paginate 50 rows per page
  ↓
Click row → show entry detail modal
```

### Post Journal Flow
```
User clicks "+ Bút toán thủ công" (sidebar or trial balance)
  ↓
PostJournalModal opens
  ↓
User fills: date, description, line pairs (DR/CR)
  ↓
Real-time validation: sum(debit) === sum(credit)?
  ↓
If balanced & complete: "Lưu bút toán" enabled
  ↓
POST /api/v1/journal-entries
  ↓
Success → close modal, toast, refetch trial-balance & account-statement
Error → show error banner inside modal
```

---

## 🎯 Key Constraints

1. **Running Balance** — Calculated client-side from opening balance + cumsum
2. **Double-Entry Validation** — Enforced before POST (client-side) and on server
3. **Debounce Search** — 200ms on account combobox
4. **No Form Reset on Overlay Click** — Only on explicit "Hủy" or successful submit
5. **Append-Only Journal Entries** — No edit/delete after posting
6. **Stale Times**:
   - Trial Balance: 60s
   - Account Statement: 30s
   - Chart of Accounts: 300s

---

## 🚀 Testing Checklist

- [ ] Trial Balance loads with correct totals
- [ ] Currency filter updates data
- [ ] Export Excel downloads .xlsx
- [ ] Account type groups expand/collapse
- [ ] PSP account warnings appear
- [ ] Click account → navigates to statement
- [ ] Account Statement shows running balance
- [ ] Date range filter recalculates correctly
- [ ] Pagination works (50 rows/page)
- [ ] Click ledger row → detail modal
- [ ] Post Journal Modal: debit/credit validation
- [ ] Post Journal: reference auto-generates
- [ ] Post Journal: submit disabled when imbalanced
- [ ] Post Journal: success updates trial balance
- [ ] Sidebar buttons work

---

## 📦 Dependencies Already Installed

- `@tanstack/react-query` — Data fetching
- `@radix-ui/*` — UI primitives (for future use)
- `lucide-react` — Icons
- `tailwindcss` — Styling

---

## 🔐 PSP-Specific Alerts

Configured in Trial Balance page:

```
331 Merchant Payable → Alert if balance < 0 (overpaid)
131 Merchant Receivable → Alert if balance > 30 days outstanding
1121/1122/1123 Float accounts → Alert if balance < 0 (negative float)
```

These accounts have yellow background + warning icon if condition met.

---

## 📝 Notes

- All queries use React Query with configurable stale times
- Modal doesn't reset on escape/overlay click to prevent data loss
- PostJournalModal generates reference as: `MAN-YYYYMMDD-{seq}`
- Error messages from server are displayed in banner, not toast
- Running balance displayed in red if negative, black if positive
