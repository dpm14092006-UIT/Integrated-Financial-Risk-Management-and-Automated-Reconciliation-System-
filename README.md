# ERP Fin Risk System (MVP Demo)

This workspace provides a clean, OOP-oriented scaffold for an end-to-end AML risk demo:
- Manual transaction ingest -> score -> analyst/CFO review -> CSV export.
- DuckDB is the system-of-record database (local file).
- FastAPI provides REST endpoints for workflow and dashboard.
- Next.js provides the web UI.

## Quickstart (Backend)
This repo pins Python dependencies that work best with Python 3.11.

1. Create a Python 3.11 virtual environment:
   - `cd "D:\Finance System\erp_fin_risk_system\backend_service"`
   - `py -3.11 -m venv .venv311`
2. Install dependencies:
   - `.\.venv311\Scripts\python.exe -m pip install -r requirements.txt`
3. Run API:
   - `.\.venv311\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000`

## Quickstart (Frontend)
1. Install Node.js + npm.
2. Install dependencies (recommended to put npm cache on `D:` if `C:` is full):
   - `cd "D:\Finance System\erp_fin_risk_system\frontend_workspace"`
   - `$env:NPM_CONFIG_CACHE="D:\npm-cache"; New-Item -ItemType Directory -Force $env:NPM_CONFIG_CACHE | Out-Null`
   - `npm install`
3. Run UI:
   - `npm run dev`

Optional: build production bundle:
- `npm run build`

## Database
DuckDB file lives at data/app.duckdb (created on first run).

## Notes
This is a template scaffold. Business logic is located in backend_service/app/api_gateway.
