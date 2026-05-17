# Deployment Plan: Vercel + Supabase

## Current State

- Frontend: Next.js 14 app in `frontend/`; suitable for Vercel.
- Backend: FastAPI service in `backend/`; uses DuckDB files through `DATABASE_PATH`.
- Runtime dependencies: Redis and the AI engine container are used by the backend.
- Supabase: no Supabase client, no PostgreSQL adapter, and no SQL migration set exists yet.

Because the backend is currently DuckDB-based, Supabase can be used immediately for project management/secrets, but it cannot replace the runtime database without a database-porting phase. DuckDB SQL and PostgreSQL/Supabase SQL are not fully interchangeable, and the service layer is typed against `duckdb.DuckDBPyConnection`.

## Vercel Frontend Deployment

Set the Vercel project root directory to:

```text
erp-psp/frontend
```

Use these build settings:

```text
Framework Preset: Next.js
Install Command: npm ci
Build Command: npm run build
Output Directory: .next
Node.js: 20.x
Region: Singapore (sin1)
```

Required Vercel environment variables:

```text
NEXT_PUBLIC_API_BASE_URL=https://<backend-domain>
INTERNAL_API_BASE_URL=https://<backend-domain>
JWT_SECRET=<same-secret-as-backend>
JWT_ALGORITHM=HS256
COOKIE_SECURE=true
IFRMARS_LOCAL_AUTH=0
NEXT_PUBLIC_RECON_TOLERANCE=0.005
```

The same frontend variables are listed in `frontend/env.example`.

For a private demo without a deployed backend, `IFRMARS_LOCAL_AUTH=1` allows local/demo token minting in the Next.js API routes. Do not use that setting for production.

## Backend Requirement

Vercel should not host this FastAPI backend because it needs:

- a writable DuckDB database file;
- Redis for rate limiting/events/tasks;
- the AI engine service;
- long-lived or container-style runtime behavior.

Deploy the backend and AI engine to a container platform such as Fly.io, Render, Railway, ECS, or a VPS. After that, point Vercel to the backend domain with `NEXT_PUBLIC_API_BASE_URL` and `INTERNAL_API_BASE_URL`.

Backend production environment variables:

```text
DATABASE_PATH=/app/data/erp.duckdb
REDIS_URL=redis://<redis-host>:6379/0
BENTOML_URL=https://<ai-engine-domain>
JWT_SECRET=<same-secret-as-vercel>
JWT_ALGORITHM=HS256
JWT_EXPIRE_MINUTES=30
ENVIRONMENT=production
LOG_LEVEL=INFO
SEED_MASTER_DATA=false
SEED_ANALYTICS_DATA=false
SEED_DEMO_DOCUMENTS=false
CORS_ORIGINS=https://<vercel-domain>
```

If this is a demo environment, run one initial boot with `ENVIRONMENT=demo` and `SEED_MASTER_DATA=true`, then switch back to production settings after data is initialized.

## Supabase Migration Plan

Use Supabase Postgres only after a planned migration:

1. Generate PostgreSQL DDL from `backend/app/db/migrations.py`.
2. Replace DuckDB connection management with a PostgreSQL connection pool or SQLAlchemy/SQLModel session.
3. Port service queries that depend on DuckDB-specific behavior.
4. Add Supabase SQL migrations under a dedicated migration directory.
5. Run backend test suites against Postgres in CI.
6. Enable Supabase Auth/Storage only after deciding whether the existing JWT auth remains authoritative.

Recommended Supabase environment variables for the future Postgres adapter:

```text
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_ANON_KEY=<anon-key>
SUPABASE_SERVICE_ROLE_KEY=<service-role-key>
DATABASE_URL=postgresql://postgres:<password>@db.<project-ref>.supabase.co:5432/postgres
```

Do not expose `SUPABASE_SERVICE_ROLE_KEY` in Vercel public variables or browser code.

## Deployment Order

1. Deploy backend, Redis, and AI engine to a container platform.
2. Verify backend `/health` and `/api/v1/auth/login`.
3. Create the Vercel project from `erp-psp/frontend`.
4. Add Vercel environment variables.
5. Deploy Vercel and test `/api/health`, login, finance pages, and executive pages.
6. Start the Supabase Postgres migration as a separate implementation phase.

## References

- Vercel project configuration: https://vercel.com/docs/project-configuration/vercel-json
- Supabase Postgres connection options: https://supabase.com/docs/reference/postgres/connection-strings
