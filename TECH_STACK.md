# Tech Stack and Installation Guide

This document lists the full technology stack for the ERP Financial Risk System and how to install it on Windows. It is split into MVP (required now) and Full Stack (planned modules).

## 1) System Prerequisites
- Windows 10/11
- Python 3.11+ (recommended)
- Node.js 18+ with npm
- Git (optional)
- Redis (required only if you enable Celery or SSE Pub/Sub)

Install Python and Node.js from official sites:
- Python: https://www.python.org/downloads/
- Node.js: https://nodejs.org/en/download
- Redis (Windows): https://github.com/microsoftarchive/redis/releases

Verify versions in PowerShell:
```powershell
python --version
node --version
npm --version
```

## 2) MVP Backend (FastAPI + DuckDB)
Location: backend_service/

Required Python packages (already in requirements.txt):
- fastapi
- uvicorn[standard]
- duckdb
- pydantic
- python-multipart

Install:
```powershell
cd "d:\Finance System\erp_fin_risk_system\backend_service"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Run API:
```powershell
python -m uvicorn app.main:app --reload --port 8000
```

## 3) Data Engineering Stack (Module 1)
Used by the Micro-Lakehouse pipeline and reconciliation engine.

Core packages:
- polars
- pyarrow (Parquet)
- duckdb (already in MVP)
- apscheduler (or celery + redis)

Install:
```powershell
pip install polars pyarrow apscheduler
```

If using Celery + Redis:
```powershell
pip install celery redis
```

## 4) AI / Deep Learning Stack (Module 3)
Used for AML classification and anomaly detection.

Core packages:
- torch (PyTorch)
- pytorch-tabnet
- lightgbm
- pyod
- scikit-learn
- imbalanced-learn

Install (CPU only):
```powershell
pip install torch pytorch-tabnet lightgbm pyod scikit-learn imbalanced-learn
```

## 5) Model Serving (BentoML)
Used to serve AI models independently.

Install:
```powershell
pip install bentoml
```

## 6) Frontend Stack (Next.js + TypeScript)
Location: frontend_workspace/

Core packages:
- next
- react
- react-dom
- typescript
- tailwindcss
- zustand

Install:
```powershell
cd "d:\Finance System\erp_fin_risk_system\frontend_workspace"
npm install
```

Run UI:
```powershell
npm run dev
```

Optional UI packages (planned):
- @tanstack/react-query (API caching)
- recharts (charts)
- shadcn/ui (component system)
- comlink (web workers)

Install optional UI packages:
```powershell
npm install @tanstack/react-query recharts comlink
```

## 7) Notes by Role
- Database Architect: DuckDB, SQLModel/SQLAlchemy (if you add ORM), optimized SQL.
- Data Engineer: Polars, Parquet, DuckDB, Celery/Redis or APScheduler.
- AI Integrator: PyTorch, TabNet, LightGBM, PyOD, imbalanced-learn, BentoML.
- Fullstack: FastAPI, Next.js, TypeScript, Tailwind, Zustand, Recharts, SSE.

## 8) Optional Dev Tools
- VS Code Python extension
- VS Code ESLint + Prettier (frontend)
- Docker Desktop (if containerizing)
