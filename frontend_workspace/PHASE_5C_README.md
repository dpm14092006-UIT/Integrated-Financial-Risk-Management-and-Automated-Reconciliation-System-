# Phase 5-C: Ledger & Journal Management

## 🎯 What's New

Three integrated accounting screens for managing general ledger:

### 1. **Trial Balance** (`/finance/master-data/trial-balance`)
- End-of-period account balance snapshot
- Date-based and currency filtering
- Expandable account type grouping (ASSET, LIABILITY, EQUITY, REVENUE, EXPENSE)
- Summary metrics: Total Assets, Liabilities, Equity, Balance Status
- PSP-specific warnings for critical accounts (Merchant Payable, Float, etc.)
- Excel export
- Click any account → view detailed ledger

### 2. **Account Statement** (`/finance/master-data/account-statement/:accountId`)
- Detailed ledger for a single account
- Date range filtering
- Running balance calculation (client-side)
- Pagination (50 rows/page)
- Click ledger entry → view full journal entry details
- Opening/Closing balance cards

### 3. **Post Journal Modal** (trigger from sidebar or Trial Balance)
- Double-entry form for manual journal entries
- Dynamic DR/CR line pairs
- Real-time balance validation
- Reference auto-generation
- Success notifications with automatic data refresh

---

## 📁 New Files Created

### Pages
```
src/app/(workspace_accounting)/finance/master-data/
├── trial-balance/
│   └── page.tsx           # Trial Balance screen
└── account-statement/
    └── [accountId]/
        └── page.tsx       # Account Statement screen
```

### Components
```
src/components/finance/
├── AccountCombobox.tsx     # Searchable account selector (debounced)
└── PostJournalModal.tsx    # Journal entry form dialog

src/components/ui/
└── ToastContainer.tsx      # Toast notification display
```

### Hooks
```
src/hooks/
├── useLedger.ts           # Trial Balance, Account Statement, Chart of Accounts, Post Journal
├── useDebounce.ts         # Debounce utility (200ms for search)
└── useToast.ts            # Toast notification state
```

### Updated Files
```
src/components/layout/
└── Sidebar.tsx            # Added Trial Balance, Account Statement links + Journal button

src/components/ui/
└── Button.tsx             # Added variant support (default, outline, ghost)

src/app/(workspace_accounting)/
└── master-data/page.tsx   # Added links to Trial Balance & Account Statement
```

### Documentation
```
PHASE_5C_IMPLEMENTATION.md  # Complete API spec & data flow
PHASE_5C_README.md         # This file
```

---

## 🔌 Required Backend APIs

Your backend must implement these endpoints:

### 1. GET `/api/v1/trial-balance`
Returns account balances as of a date in a specific currency.

```bash
GET /api/v1/trial-balance?as_of=2026-05-09&currency=VND
```

### 2. GET `/api/v1/trial-balance/export`
Returns XLSX file of trial balance.

```bash
GET /api/v1/trial-balance/export?as_of=2026-05-09&currency=VND
# Response: Binary XLSX file
```

### 3. GET `/api/v1/accounts/{accountId}/statement`
Returns ledger entries for an account within a date range.

```bash
GET /api/v1/accounts/{accountId}/statement?from_date=2026-05-01&to_date=2026-05-31
```

### 4. GET `/api/v1/accounts`
Returns chart of accounts (used by account combobox).

```bash
GET /api/v1/accounts
```

### 5. POST `/api/v1/journal-entries`
Creates a new journal entry with double-entry validation.

```bash
POST /api/v1/journal-entries
Content-Type: application/json

{
  "entryDate": "2026-05-09",
  "reference": "MAN-20260509-001",
  "description": "FX revaluation adjustment",
  "lines": [
    {
      "accountId": "uuid-1",
      "debit": 1000000,
      "credit": 0,
      "currency": "VND",
      "note": "Optional note"
    },
    {
      "accountId": "uuid-2",
      "debit": 0,
      "credit": 1000000,
      "currency": "VND",
      "note": "Optional note"
    }
  ]
}

# Success (201):
{ "entryId": "uuid", "reference": "MAN-20260509-001" }

# Error (400):
{ "message": "Debit 1,000,000 ≠ Credit 900,000" }
```

**See `PHASE_5C_IMPLEMENTATION.md` for full endpoint specs.**

---

## 🚀 Quick Start

### 1. Ensure APIs are ready
Implement the 5 endpoints above on your backend.

### 2. Add ToastContainer to Root Layout
```tsx
// src/app/layout.tsx
import { ToastContainer } from '@/components/ui/ToastContainer';
import { useToast } from '@/hooks/useToast';

export default function RootLayout({ children }) {
  const { toasts } = useToast(); // ⚠️ This won't work in Server Component
  // Better: Move ToastContainer to a separate client component
  
  return (
    <html>
      <body>
        {children}
        <ToastContainer toasts={toasts} />
      </body>
    </html>
  );
}
```

### 3. Test in Development
```bash
npm run dev
```

Visit:
- `/finance/master-data/trial-balance` — Trial Balance
- `/master-data` — Master Data hub (links to both screens)

---

## 🧪 Testing Checklist

### Trial Balance
- [ ] Page loads with account data
- [ ] Date picker changes "as_of" date
- [ ] Currency dropdown filters correctly
- [ ] Summary metrics match data
- [ ] "Cân bằng" status shows correctly
- [ ] Account type groups expand/collapse
- [ ] PSP account warnings appear (color + icon)
- [ ] Click account row → navigates to Account Statement
- [ ] "Export Excel" downloads .xlsx
- [ ] "+ Bút toán thủ công" button opens modal

### Account Statement
- [ ] Breadcrumb navigates back to Trial Balance
- [ ] Date range filter recalculates rows
- [ ] Opening balance displays
- [ ] Running balance calculates correctly (cumulative)
- [ ] Negative balance shows in red
- [ ] Pagination works (50 rows/page)
- [ ] Click ledger row → detail modal with all lines
- [ ] Closing balance + totals in footer

### Post Journal Modal
- [ ] Modal opens from sidebar button
- [ ] Modal opens from Trial Balance button
- [ ] Date defaults to today
- [ ] Reference auto-generates if left blank: `MAN-YYYYMMDD-{seq}`
- [ ] Can add/remove line pairs
- [ ] Account combobox searches by code + name
- [ ] Real-time validation: "Lệch ₫X" (red) if imbalanced
- [ ] "✓ Cân bằng" (green) when debit == credit
- [ ] "Lưu bút toán" disabled until balanced
- [ ] Submit POST /api/v1/journal-entries
- [ ] Success → toast + close modal + refetch trial balance
- [ ] Error (400) → show error banner inside modal (not toast)
- [ ] Modal doesn't reset on escape (only on submit or "Hủy")

### Data Refresh
- [ ] Trial Balance refetches after posting journal
- [ ] Account Statement refetches after posting journal
- [ ] Accounts list (combobox) remains cached 300s

---

## 🔐 Security & Data Validation

### Frontend (Client-Side)
- ✅ Double-entry check: Sum(debit) === Sum(credit)
- ✅ Required fields: date, description, at least 1 DR & 1 CR line
- ✅ Reference auto-generated if blank

### Backend (Server-Side) — **You must implement:**
- ✅ Validate debit/credit balance again (defense in depth)
- ✅ Validate all accountIds exist & belong to the tenant
- ✅ Check account permissions (user can post to these accounts)
- ✅ Audit log: who posted, when, reference
- ✅ Append-only: no edit/delete after posting
- ✅ Currency consistency validation

---

## 🎨 Styling & Customization

All components use **Tailwind CSS**. Key classes:

- **Colors:** `text-green-600`, `text-red-600`, `bg-yellow-50`
- **Typography:** `text-sm`, `font-medium`, `font-bold`
- **Layout:** `grid grid-cols-2`, `flex gap-2`

To customize:
- Edit colors in component className attributes
- Or update Tailwind config in `tailwind.config.js`

---

## 📊 Data Flow Diagram

```
User visits /finance/master-data/trial-balance
│
├─ GET /api/v1/trial-balance?as_of=...&currency=...
│  └─ Grouped by AccountType + Render
│
├─ Click account row
│  └─ Navigate to /finance/master-data/account-statement/{accountId}
│     ├─ GET /api/v1/accounts/{accountId}/statement?from_date=...&to_date=...
│     └─ Calculate running balance client-side
│        └─ Render paginated ledger
│
└─ Click "+ Bút toán thủ công"
   └─ PostJournalModal opens
      ├─ GET /api/v1/accounts (chart of accounts)
      │  └─ Populate account combobox
      │
      ├─ User enters data (date, description, DR/CR lines)
      │  └─ Real-time validation: debit === credit?
      │
      └─ Click "Lưu bút toán"
         ├─ POST /api/v1/journal-entries
         │  ├─ Success → Close modal, toast, refetch trial-balance
         │  └─ Error → Show error banner
         │
         └─ Trial Balance + Account Statement queries invalidated
            └─ React Query refetches on next access
```

---

## 🐛 Troubleshooting

### "Cannot find module '@/components/finance/...'"
- Ensure `src/components/finance/` directory exists
- Check import paths use correct casing

### "useLedger undefined"
- Ensure `src/hooks/useLedger.ts` is created
- Import path should be `@/hooks/useLedger`

### Combobox not showing results
- Check `GET /api/v1/accounts` returns data
- Verify search is case-insensitive
- Check debounce delay (200ms)

### Trial Balance shows 0s
- Verify backend API returns non-null values
- Check `asOf` date is valid
- Confirm currency parameter is supported

### "Lệch ₫X" always shows even when balanced
- Check number precision (use 2 decimal places)
- Ensure debit/credit are parsed as floats, not strings

### Modal doesn't close after submit
- Check onSuccess callback is firing
- Verify `onOpenChange(false)` is called
- Check for console errors

---

## 📈 Performance Considerations

### React Query Stale Times
```
Trial Balance:      60s   (updated frequently, user-facing)
Account Statement:  30s   (detailed view, less frequent)
Chart of Accounts: 300s   (master data, rarely changes)
```

### Pagination
- Account Statement: 50 rows per page (adjust if needed)
- No infinite scroll (pagination simplifies state)

### Search Debounce
- AccountCombobox: 200ms debounce (prevents API spam)

### Client-Side Calculations
- Running balance computed client-side (no extra API call)
- Group/filter/sort done in React (fast)

---

## 📝 Notes

- **Reference auto-generation:** `MAN-YYYYMMDD-{sequence}`
- **Running balance formula:** `opening_balance + sum(debit - credit)`
- **Append-only ledger:** Manual journal entries cannot be edited/deleted
- **PSP accounts:** 331 (Merchant Payable), 131 (Merchant Receivable), 1121/1122/1123 (Float)

---

## 🎓 Next Steps

1. **Implement backend APIs** — Use `PHASE_5C_IMPLEMENTATION.md` as spec
2. **Add ToastContainer to layout** — For global toast support
3. **Test all flows** — See Testing Checklist above
4. **Customize styling** — Update Tailwind colors/spacing as needed
5. **Monitor performance** — Use browser DevTools to check load times
6. **Add audit logging** — Track who posts what journal entries

---

**Questions?** See `PHASE_5C_IMPLEMENTATION.md` for full technical details.
