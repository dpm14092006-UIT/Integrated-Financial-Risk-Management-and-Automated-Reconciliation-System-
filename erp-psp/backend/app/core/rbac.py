from enum import Enum

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer

from app.core.security import decode_jwt


class Role(str, Enum):
    ADMIN            = "ADMIN"
    FINANCE          = "FINANCE"
    CFO              = "CFO"
    CHIEF_ACCOUNTANT = "CHIEF_ACCOUNTANT"
    COMPLIANCE       = "COMPLIANCE"
    VIEWER           = "VIEWER"


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


def require_role(*roles: Role):
    """FastAPI dependency — kiểm tra role từ JWT token."""

    async def checker(token: str = Depends(oauth2_scheme)):
        payload = decode_jwt(token)
        try:
            user_role = Role(payload.get("role"))
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Token role không hợp lệ",
            ) from exc

        # ADMIN bypass toàn bộ
        if user_role == Role.ADMIN:
            return payload

        if user_role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role {user_role} không có quyền truy cập endpoint này",
            )
        return payload

    return checker


def get_current_user(token: str = Depends(oauth2_scheme)) -> dict:
    """Trả về JWT payload của user hiện tại (không kiểm tra role)."""
    return decode_jwt(token)
