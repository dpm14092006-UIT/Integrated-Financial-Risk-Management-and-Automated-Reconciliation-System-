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

## Environment

Copy `.env.example` to `.env` for local changes. Application code reads settings through `backend/app/core/config.py`; it does not parse `.env` files directly.

## Data

DuckDB and Parquet cache files are mounted at `./data`:

- `data/statements`: bank statement Parquet cache.
- `data/features`: AI feature store Parquet.
