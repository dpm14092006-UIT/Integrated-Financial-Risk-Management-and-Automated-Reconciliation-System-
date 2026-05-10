from __future__ import annotations

from enum import Enum
from typing import Callable

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

_bearer = HTTPBearer(auto_error=False)


class Role(str, Enum):
    ADMIN = "ADMIN"
    FINANCE = "FINANCE"
    CFO = "CFO"
    VIEWER = "VIEWER"


def require_role(*allowed: Role) -> Callable:
    """FastAPI dependency that validates the caller's role.

    Full JWT verification is wired in during the auth-merge phase.
    Until then every authenticated request is accepted so other features
    can be developed and tested without a token.
    """

    async def _check(
        credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    ) -> None:
        # TODO: decode JWT and verify role membership once auth is merged.
        # Current behaviour: pass-through (no token required).
        pass

    return _check
