# ERP PSP

Scaffold for an in-house ERP platform for a Vietnamese Payment Service Provider. The stack supports multi-channel payments, reconciliation, double-entry accounting, and AML risk workflows aligned with Circular 09/2023/TT-NHNN.

## Services

- `redis`: queue/cache broker on port `6379`.
- `backend`: FastAPI service on port `8000`, using file-based DuckDB at `DATABASE_PATH`.
- `ai-engine`: internal FastAPI/BentoML-ready scoring service on port `3000` inside Docker only.
- `frontend`: Next.js app on port `3001`.

## Run

```bash
docker compose up -d --build
```

Then open:

- Backend health: http://localhost:8000/health
- Frontend: http://localhost:3001

## Preflight Tests

Run in-process connectivity checks without requiring live services:

```bash
python -m pytest tests/backend/test_system_connectivity.py -q -n 0
```

Run against a locally running stack:

```powershell
$env:RUN_LIVE_CONNECTIVITY='1'; python -m pytest tests/backend/test_system_connectivity.py::TestLiveConnectivity -q -n 0
```

## Environment

Copy `.env.example` to `.env` for local changes. Application code reads settings through `backend/app/core/config.py`; it does not parse `.env` files directly.

## Deployment

Frontend deployment to Vercel is prepared in `frontend/vercel.json` and `frontend/env.example`.
See `docs/deployment-vercel-supabase.md` for the Vercel settings, required environment variables, backend hosting requirements, and the Supabase migration plan.

Startup seed flags:

- `SEED_MASTER_DATA=true`: seed required local/dev master data such as users, company codes, chart of accounts, fiscal periods, RBAC roles, approval thresholds, tax/FX, and base PSP masters.
- `SEED_ANALYTICS_DATA=false`: keep disabled by default so backend startup does not generate large demo transaction/reconciliation datasets.
- `SEED_DEMO_DOCUMENTS=false`: keep disabled by default so backend startup does not generate sample invoices, bills, journals, or reconciliation documents.

## Data

DuckDB and Parquet cache files are mounted at `./data`:

- `data/statements`: bank statement Parquet cache.
- `data/features`: AI feature store Parquet.
- `data/erp.duckdb`: runtime database; rename or delete manually only when you intentionally want a clean local reset.
- `data/statements/uploads`: imported statement files; safe to clean manually when resetting local imports.
