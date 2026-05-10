from fastapi import APIRouter


router = APIRouter(prefix="/reconciliation", tags=["reconciliation"])


@router.get("/status")
def reconciliation_status():
    return {"status": "placeholder"}
