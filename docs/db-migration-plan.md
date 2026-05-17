# Kế hoạch thay đổi cơ sở dữ liệu (không dùng PostgreSQL) — Fintech Accounting + Reconciliation + AI Risk

> Trạng thái: **Plan only (chưa thực thi)**  
> Repo: `D:\Finance System\erp-psp`  
> Mục tiêu: thay **DuckDB** (demo/analytics/local) bằng **OLTP production-grade** cho phân hệ fintech accounting + reconciliation + AI risk.

## 1) Phạm vi & nguyên tắc

### 1.1 Phạm vi
- Backend runtime DB hiện tại: `data/erp.duckdb`.
- Các module bị ảnh hưởng trực tiếp:
  - Accounting foundation + Ledger/Journal
  - AR/AP (invoices, bills)
  - Reconciliation (bank_statements, statement_imports, reconciliation_results…)
  - Risk/AI (risk_scores, xai_explanations, drift_monitoring_runs, ml_model_registry, review_feedback…)
  - RBAC/Audit (users, audit_trail, approval_thresholds, risk_thresholds…)

### 1.2 Không nằm trong phạm vi (ở plan này)
- Không redesign nghiệp vụ (workflow, statuses) trừ khi bắt buộc do khác biệt DB.
- Không thay đổi AI-engine model artifacts.
- Không thay đổi frontend trừ khi phát sinh contract/API bắt buộc.

### 1.3 Nguyên tắc chất lượng (ERP-grade)
- **ACID** cho bút toán và các luồng ghi tài chính.
- **Immutability**: audit append-only, posted journal immutable (reversal-only).
- **Idempotency** cho import (file hash) và batch scoring.
- **Traceability**: drill-down report → journal lines → source document/transaction.
- **Backup/PITR** (point-in-time restore) + retention.
- **Migration safety**: có rollback plan, có test suite + rehearsal.

## 2) Chọn nền tảng DB (không PostgreSQL)

### 2.1 Ứng viên khuyến nghị

#### Option A — MySQL 8 (InnoDB) (OLTP 1-node/primary-replica)
**Phù hợp khi**: ưu tiên vận hành dễ, chi phí thấp, OLTP chuẩn, không cần multi-region active-active.
- Ưu: phổ biến, replication/backup tooling phong phú, performance tốt, đội dev dễ tuyển.
- Nhược: một số tính năng/expressiveness kém Postgres; cần kỷ luật schema & indexing.

#### Option B — SQL Server (Enterprise OLTP + compliance)
**Phù hợp khi**: cần compliance/audit mạnh, temporal table, tooling enterprise, đội vận hành quen Microsoft.
- Ưu: ACID/locking mạnh, tool tốt, feature enterprise.
- Nhược: license cost, vận hành nặng.

#### Option C — CockroachDB (distributed SQL)
**Phù hợp khi**: cần multi-region, scale-out, HA cao (đổi lấy complexity).
- Ưu: SQL, strong consistency, HA, scale.
- Nhược: tuning contention/hot-key; một số pattern tài chính cần thiết kế kỹ.

### 2.2 Tiêu chí quyết định nhanh
- Nếu **không cần** multi-region active-active → **MySQL 8** hoặc **SQL Server**.
- Nếu **cần** multi-region active-active → **CockroachDB**.

> Chốt lựa chọn DB sẽ quyết định: kiểu migration tool, type mapping, DDL constraints, transaction isolation, và chiến lược cutover.

## 3) Hiện trạng kỹ thuật (điểm cần chuyển)

### 3.1 Nguồn sự thật schema hiện tại
- DuckDB schema/migrations: `backend/app/db/migrations.py`
- Seed tối thiểu: `backend/app/db/seed.py` + flags trong `backend/app/core/config.py`

### 3.2 Các pattern cần chú ý khi chuyển DB
- DuckDB không enforce FK như RDBMS OLTP → cần bổ sung FK/constraints ở DB mới (nếu phù hợp).
- Một số logic đang dựa trên “đơn giản hoá demo”, cần nâng chuẩn:
  - transaction mutability / logical delete / event sourcing
  - audit retention & immutability
  - job scheduling + locking (để tránh double-run)

## 4) Kiến trúc dữ liệu mục tiêu (khuyến nghị)

### 4.1 OLTP DB (MySQL/SQLServer/Cockroach) là source-of-truth
- Tất cả bảng nghiệp vụ & audit ở OLTP DB.

### 4.2 Parquet “staging/lake” cho import lớn (optional nhưng khuyến nghị)
- Lưu file import đã chuẩn hoá dưới dạng Parquet (zstd) để:
  - replay import,
  - audit/forensic,
  - batch processing nhanh,
  - tách I/O file khỏi OLTP.
- Gợi ý cấu trúc:
  - `data/transactions/imports/*.parquet`
  - `data/statements/*.parquet`

> Parquet **không thay thế OLTP**; nó là tầng staging/archival/analytics.

## 5) Kế hoạch triển khai theo giai đoạn (không thực thi ngay)

### Phase 0 — Chuẩn bị & quyết định nền tảng
1. Chốt DB target (MySQL/SQLServer/Cockroach).
2. Chốt môi trường chạy DB (Docker local + staging).
3. Chốt policy backup/PITR/retention.
4. Chốt SLO: latency, TPS, RPO/RTO.

**Deliverables**
- `docker-compose` dịch vụ DB (dev/staging).
- Tài liệu kết nối (`DATABASE_URL`, credentials, SSL).

### Phase 1 — Tách lớp DB & chuẩn hoá migrations
1. Introduce DB abstraction:
   - `get_db()` trả connection/session theo driver mới.
   - Repository layer hoặc query adapter (tối thiểu).
2. Migrations:
   - Chuyển `backend/app/db/migrations.py` sang tool phù hợp:
     - MySQL: Alembic + SQLAlchemy/MySQL driver
     - SQL Server: Alembic + mssql driver
     - Cockroach: Alembic hoặc tool tương thích
3. Type mapping:
   - UUID, TIMESTAMPTZ, JSON, DECIMAL, enums/check constraints.
4. Indexing:
   - đảm bảo các index load-bearing được tạo.

**Acceptance**
- Backend boot OK với DB mới rỗng.
- Seed master data tối thiểu OK.
- Health check OK.

### Phase 2 — Data migration (rehearsal)
1. Export dữ liệu từ DuckDB:
   - snapshot `erp.duckdb`
   - export theo bảng → CSV/Parquet.
2. Transform:
   - normalize timestamps UTC,
   - map enums/status,
   - dedupe theo unique keys.
3. Import vào DB mới:
   - bulk load (LOAD DATA / BCP / COPY-like)
4. Verify:
   - row counts,
   - referential integrity,
   - trial balance balanced,
   - sample drill-down report.

**Acceptance**
- Chạy test suite integration against DB mới pass.
- Báo cáo chính (trial balance, BS/IS/CF) match.

### Phase 3 — Dual-write hoặc read-switch (tùy mức rủi ro)
**Option 1 (an toàn hơn)**: dual-write (DuckDB + DB mới) trong 1 thời gian.
- Rủi ro: viết kép khó; cần idempotency & reconciliation.

**Option 2 (nhanh hơn)**: switch read/write sang DB mới sau rehearsal.
- Freeze import/job trong window cutover.

**Acceptance**
- Không mất dữ liệu; không double-post journal; audit không bị gap.

### Phase 4 — Cutover production & decommission DuckDB
1. Chọn cutover window.
2. Freeze writes (import/recon/jobs) → final sync.
3. Switch backend config sang DB mới.
4. Monitor: error rates, slow queries, deadlocks.
5. Rollback plan: switch back nếu fail.

## 6) Checklist kỹ thuật theo module

### 6.1 Ledger/Journal
- Transaction isolation (repeatable read/serializable theo nhu cầu).
- Locking tránh double approve/post/reverse.
- Unique document number sequence (nếu có).

### 6.2 Reconciliation
- Idempotency theo `file_hash`.
- Batch run locking: 1 bank_code + 1 period không chạy song song.

### 6.3 Risk/AI
- `risk_scores` insert idempotent (transaction_id + scored_at/version).
- Partitioning/retention cho drift monitoring.

### 6.4 Audit
- Append-only table policy.
- Retention + export.

## 7) Performance plan (DB mới)
- Xác định top queries:
  - `/transactions` list/summary
  - reconciliation dashboard
  - trial balance & drill-down
- Add indexes:
  - transactions: `(classification)`, `(created_at)`, `(workflow_status)`, `(risk_score)`, `(txn_date)`
  - risk_scores: `(transaction_id, scored_at)`
  - audit_trail: `(entity_type, entity_id)`, `(performed_at)`
- Review query plans (EXPLAIN) + add covering indexes nếu cần.

## 8) Rủi ro & giảm thiểu
- **Status/enums mismatch** → migration mapping + compatibility layer.
- **Timezones** → standardize UTC at boundary + DB column types.
- **Data loss during cutover** → freeze window + checksum verification.
- **Double-run jobs** → DB locks + idempotency keys.

## 9) Các câu hỏi cần bạn chốt trước khi viết plan “thực thi”
1. DB target bạn muốn chọn: **MySQL 8** / **SQL Server** / **CockroachDB**?
2. Deploy environment: local-only hay có staging/production cloud?
3. Mục tiêu HA: 1 primary + 1 replica đủ hay cần multi-region?
4. Dữ liệu hiện có trong `erp.duckdb` có cần migrate sang DB mới không, hay reset sạch?

