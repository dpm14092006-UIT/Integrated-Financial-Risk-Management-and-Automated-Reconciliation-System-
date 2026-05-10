from fastapi import APIRouter, HTTPException


router = APIRouter(prefix="/stream", tags=["stream"])


@router.get("/alerts")
def stream_alerts():
    raise HTTPException(status_code=501, detail="SSE not implemented in MVP")
