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

_LOGIN_WINDOW_SECONDS = 300   # 5-minute sliding window
_LOGIN_MAX_ATTEMPTS = 5       # max failed attempts before lockout


async def _check_login_rate_limit(request: Request, redis_client: redis.Redis) -> None:
    """Raise HTTP 429 if the client IP has exceeded the failed-login threshold.

    Fix: the login endpoint had no rate limiting, making it trivially vulnerable
    to brute-force password attacks.  We use Redis (already required by the app)
    to track failed attempts per IP with a 5-minute rolling window.
    """
    client_ip = (request.client.host if request.client else "unknown")
    key = f"login_fail:{client_ip}"
    attempts = await redis_client.get(key)
    if attempts and int(attempts) >= _LOGIN_MAX_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please try again in 5 minutes.",
            headers={"Retry-After": str(_LOGIN_WINDOW_SECONDS)},
        )


@router.post("/login", response_model=TokenResponse)
async def login(
    request: Request,
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    redis_client: Annotated[redis.Redis, Depends(get_redis)],
):
    await _check_login_rate_limit(request, redis_client)

    row = conn.execute(
        "SELECT id, email, hashed_password, role, is_active FROM users WHERE email = ?",
        [form_data.username],
    ).fetchone()

    if not row or not row[4] or not verify_password(form_data.password, row[2]):
        # Increment the failure counter and set/refresh the TTL window.
        client_ip = (request.client.host if request.client else "unknown")
        key = f"login_fail:{client_ip}"
        pipe = redis_client.pipeline()
        pipe.incr(key)
        pipe.expire(key, _LOGIN_WINDOW_SECONDS)
        await pipe.execute()

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Successful login — clear the failure counter.
    client_ip = (request.client.host if request.client else "unknown")
    await redis_client.delete(f"login_fail:{client_ip}")

    token = create_access_token(
        subject=str(row[0]),
        settings=settings,
        extra_claims={"role": row[3], "email": row[1]},
    )
    return TokenResponse(access_token=token)
