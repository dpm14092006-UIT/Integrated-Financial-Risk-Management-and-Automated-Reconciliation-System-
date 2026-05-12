from typing import Annotated

import duckdb
import redis.asyncio as redis
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm

from app.core.config import Settings, get_settings
from app.core.dependencies import get_db, get_redis
from app.core.security import create_access_token, verify_password
from app.schemas.finance import TokenResponse


router = APIRouter(prefix="/auth", tags=["auth"])

_LOGIN_WINDOW_SECONDS = 300
_LOGIN_MAX_ATTEMPTS = 5


async def _check_login_rate_limit(request: Request, redis_client: redis.Redis | None) -> None:
    if redis_client is None:
        return
    client_ip = request.client.host if request.client else "unknown"
    key = f"login_fail:{client_ip}"
    try:
        attempts = await redis_client.get(key)
        if attempts and int(attempts) >= _LOGIN_MAX_ATTEMPTS:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many failed login attempts. Please try again in 5 minutes.",
                headers={"Retry-After": str(_LOGIN_WINDOW_SECONDS)},
            )
    except HTTPException:
        raise
    except Exception:
        pass


@router.post("/login", response_model=TokenResponse)
async def login(
    request: Request,
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    redis_client: Annotated[redis.Redis | None, Depends(get_redis)],
):
    await _check_login_rate_limit(request, redis_client)

    row = conn.execute(
        "SELECT id, email, hashed_password, role, is_active FROM users WHERE email = ?",
        [form_data.username],
    ).fetchone()

    if not row or not row[4] or not verify_password(form_data.password, row[2]):
        if redis_client is not None:
            try:
                client_ip = request.client.host if request.client else "unknown"
                key = f"login_fail:{client_ip}"
                pipe = redis_client.pipeline()
                pipe.incr(key)
                pipe.expire(key, _LOGIN_WINDOW_SECONDS)
                await pipe.execute()
            except Exception:
                pass
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if redis_client is not None:
        try:
            client_ip = request.client.host if request.client else "unknown"
            await redis_client.delete(f"login_fail:{client_ip}")
        except Exception:
            pass

    token = create_access_token(
        subject=str(row[0]),
        settings=settings,
        extra_claims={"role": row[3], "email": row[1]},
    )
    return TokenResponse(access_token=token)
