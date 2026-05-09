# PSP ERP Demo Guide

## Setup checklist

1. Build and start services:

```bash
docker compose up -d --build
```

2. Seed core data:

```bash
docker compose exec backend python -c "from app.db.connection import connect; from app.core.config import get_settings; from app.db.seed import seed_psp_data; s=get_settings(); c=connect(s.database_path); seed_psp_data(c); c.close()"
```

3. Train AI models when feature Parquet files are available:

```bash
docker compose exec ai-engine python src/train.py
```

4. Open dashboard:

```text
http://localhost:3001
```

## Run demo

Offline demo, fixed seed:

```bash
python scripts/demo_runner.py --steps all --seed 42
```

Quick version:

```bash
python scripts/demo_runner.py --steps quick --seed 42
```

Outputs:

- Simulated PSP transactions in DuckDB
- Reconciliation summary table
- Smurfing risk scoring with XAI top features
- Demo STR PDF at `demo_output/STR_report_demo.pdf`

## 5-minute talk track

1. The PSP receives batch transactions and bank statements.
2. The ledger posts payment entries with double-entry checks.
3. Reconciliation matches internal transactions to bank statements.
4. The AI stack flags suspicious smurfing patterns.
5. The CFO dashboard receives alerts through SSE without polling.
6. Compliance generates an STR report from the alert.

## Câu hỏi kỹ thuật từ hội đồng

### 1. Vì sao dùng DuckDB thay vì PostgreSQL?

DuckDB phù hợp demo/in-house analytical workload vì file-based, dễ chạy offline, nhanh cho truy vấn batch reconciliation và feature store Parquet. Production có thể thêm replication/backup discipline hoặc nâng lên OLTP database nếu concurrency cao.

### 2. Double-entry được đảm bảo ở đâu?

`ledger_service.post_journal_entry` kiểm tra debit bằng credit trước khi insert. `journal_lines` cũng có check constraint không cho một line vừa debit vừa credit.

### 3. Vì sao dùng SSE thay vì polling?

SSE giảm tải backend, latency thấp, phù hợp luồng one-way alert từ server đến CFO browser. CFO nhận risk/reconciliation/journal events gần realtime mà không refetch toàn dashboard.

### 4. AI có chạy offline không?

Demo runner chạy offline bằng scoring mô phỏng có cùng output contract. Khi BentoML/ai-engine có model artifacts, integration latency tests sẽ gọi service thật.

### 5. Làm sao kiểm soát false positive AML?

Hệ thống tách risk score, XAI feature weights và STR workflow. Analyst có thể xem lý do, đối chiếu giao dịch, rồi quyết định tạo STR thay vì tự động báo cáo.

### 6. Reconciliation chịu sai lệch phí/FX thế nào?

Exact match dùng deterministic key theo amount/currency/date. Partial match cho phép tolerance 0.5% từ Settings, sau đó Finance có thể accept/reject/manual và hệ thống hạch toán chênh lệch qua ledger.

### 7. Vì sao PaySim cần mapping sang PSP?

PaySim là transaction fraud dataset tổng quát. Simulator chuyển type/account/time sang PSP channels, bank statements và settlement lag để test end-to-end gần ngữ cảnh PSP hơn.
