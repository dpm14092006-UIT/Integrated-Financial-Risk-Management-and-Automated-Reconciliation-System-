# Merge Report: `erp_fin_risk_system` -> `erp-psp`

Generated on: 2026-05-08 (Asia/Bangkok)

## 1) Muc tieu merge

- Dich merge: `D:\Finance System\erp-psp`
- Nguon merge: `D:\Finance System\erp_fin_risk_system`
- Nguyen tac:
  - Khong xoa thu muc hien co.
  - Khong overwrite blind cac file dang hoat dong.
  - Loai tru artifact/generated: `node_modules`, `.venv*`, `__pycache__`, DB local, parquet cache.

## 2) Ket qua quet tong quan (sau khi loc artifact)

- Source files hop le: `131`
- Destination files hop le: `138`
- Trung duong dan giua 2 repo: `3` file
  - `README.md`
  - `ai-engine/bentofile.yaml`
  - `ai-engine/src/service.py`
- File trung noi dung 100%: `0`

## 3) Cac xung dot trung ten/duong dan va cach xu ly

1. `README.md`
   - Giu ban `erp-psp` (mo ta kien truc PSP moi, docker compose 4 services).
   - Ban cu duoc luu tai:
     - `legacy_import/erp_fin_risk_system/notes/README_legacy.md`

2. `ai-engine/bentofile.yaml`
   - Giu ban `erp-psp` (khop voi `src.service:app` hien tai).
   - Ban cu duoc luu tai:
     - `legacy_import/erp_fin_risk_system/notes/ai-engine_bentofile_legacy.yaml`

3. `ai-engine/src/service.py`
   - Giu ban `erp-psp` dang chay FastAPI endpoint `/score` + `/predict`.
   - Ban cu (BentoML class service) duoc nhap de doi chieu tai:
     - `ai-engine/src/service_legacy_bentoml.py`

## 4) Cac nhom source da duoc nhap vao `erp-psp`

Toan bo da duoc copy vao namespace rieng:

- `legacy_import/erp_fin_risk_system/backend_service/app/api_gateway/**`
- `legacy_import/erp_fin_risk_system/backend_service/app/ai_engine/**`
- `legacy_import/erp_fin_risk_system/backend_service/app/data_pipeline/**`
- `legacy_import/erp_fin_risk_system/backend_service/app/db_architecture/ddl/**`
- `legacy_import/erp_fin_risk_system/backend_service/app/db_architecture/vectorized_queries/**`
- `legacy_import/erp_fin_risk_system/backend_service/app/worker/**`
- `legacy_import/erp_fin_risk_system/frontend_workspace/src/**`
- `legacy_import/erp_fin_risk_system/notes/**`

So file da nhap vao `legacy_import`: `133`.

## 5) Ly do chon cach merge nay

- `erp-psp` dang la bo code moi theo cac phase ban dang lam (backend/app, frontend/app router, ai-engine/src moi).
- `erp_fin_risk_system` co cau truc cu (`backend_service`, `frontend_workspace`) va co nhieu implementation khac namespace.
- Merge truc tiep de overwrite co nguy co:
  - Vo route/API contract hien tai.
  - Xung dot auth/event/reconciliation logic da cap nhat.
  - Vo frontend structure App Router hien tai.

## 6) De xuat buoc tiep theo (neu ban muon merge logic sau cung)

1. Backend:
   - Doi chieu `legacy_import/.../api_gateway/services/*.py` voi `backend/app/services/*.py`.
   - Nhap co chon loc query/heuristic co gia tri (khong copy nguyen file).
2. DB:
   - Doi chieu `legacy_import/.../db_architecture/ddl/*.sql` voi `backend/app/db/migrations.py`.
   - Trich quy tac business (khong quay lai schema cu).
3. Frontend:
   - Doi chieu `legacy_import/.../frontend_workspace/src/components/charts/*` voi `frontend/components/*`.
   - Nhap UI logic phu hop, giu duong dan app router hien tai.

---

Neu can, toi co the chay tiep "phase merge logic" va tao patch chi tiet theo tung module (Ledger/Reconciliation/Risk) de nhap code cu vao code chinh co test kem theo.
