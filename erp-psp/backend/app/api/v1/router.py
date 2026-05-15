from fastapi import APIRouter

from app.api.v1 import accounting, ap, ar, auth, ibm, ml, pre_screening, reconciliation, sse, transactions
from app.api.v1.ledger import router as ledger_router

router = APIRouter()

router.include_router(auth.router)
router.include_router(ar.router)
router.include_router(ap.router)
router.include_router(accounting.router)
router.include_router(ledger_router)
router.include_router(reconciliation.router)
router.include_router(ibm.router)
router.include_router(ml.router)
router.include_router(pre_screening.router)
router.include_router(transactions.router)
router.include_router(sse.router)


@router.get("/status", tags=["system"])
async def api_status() -> dict[str, str]:
    return {"status": "ok", "version": "v1"}
