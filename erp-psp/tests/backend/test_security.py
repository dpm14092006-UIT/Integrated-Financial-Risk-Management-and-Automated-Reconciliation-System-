"""Comprehensive tests for security — JWT and password hashing."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from jose import jwt

from app.core.security import (
    create_access_token,
    decode_jwt,
    hash_password,
    verify_password,
)


@pytest.fixture()
def test_settings():
    from app.core.config import Settings
    return Settings(
        jwt_secret="test-jwt-secret-12345",
        jwt_algorithm="HS256",
        jwt_expire_minutes=30,
        bentoml_url="http://localhost:3000",
        redis_url="redis://localhost:6379/0",
    )


class TestPasswordHashing:
    def test_hash_returns_bcrypt(self):
        hashed = hash_password("my_password")
        assert hashed.startswith("$2b$") or hashed.startswith("$2a$")

    def test_verify_correct_password(self):
        hashed = hash_password("correct_password")
        assert verify_password("correct_password", hashed) is True

    def test_verify_incorrect_password(self):
        hashed = hash_password("correct_password")
        assert verify_password("wrong_password", hashed) is False

    def test_different_hashes_for_same_password(self):
        h1 = hash_password("same_password")
        h2 = hash_password("same_password")
        assert h1 != h2


class TestCreateAccessToken:
    def test_returns_string(self, test_settings):
        token = create_access_token("user@psp.vn", test_settings, extra_claims={"role": "FINANCE"})
        assert isinstance(token, str)
        assert len(token) > 0

    def test_extra_claims(self, test_settings):
        token = create_access_token(
            "user@psp.vn", test_settings,
            extra_claims={"role": "CFO", "email": "user@psp.vn"},
        )
        payload = jwt.decode(token, test_settings.jwt_secret, algorithms=[test_settings.jwt_algorithm])
        assert payload["role"] == "CFO"
        assert payload["email"] == "user@psp.vn"

    def test_token_has_expiry(self, test_settings):
        token = create_access_token("user@psp.vn", test_settings, extra_claims={"role": "FINANCE"})
        payload = jwt.decode(token, test_settings.jwt_secret, algorithms=[test_settings.jwt_algorithm])
        assert "exp" in payload


class TestDecodeJWT:
    def test_valid_token(self, test_settings):
        token = create_access_token(
            "user@psp.vn", test_settings,
            extra_claims={"role": "FINANCE"},
        )
        payload = decode_jwt(token, test_settings)
        assert payload["sub"] == "user@psp.vn"
        assert payload["role"] == "FINANCE"

    def test_expired_token(self, test_settings):
        payload = {
            "sub": "user@psp.vn",
            "role": "FINANCE",
            "exp": datetime.now(timezone.utc) - timedelta(hours=1),
        }
        token = jwt.encode(payload, test_settings.jwt_secret, algorithm=test_settings.jwt_algorithm)
        with pytest.raises(HTTPException) as exc_info:
            decode_jwt(token, test_settings)
        assert exc_info.value.status_code == 401

    def test_invalid_signature(self, test_settings):
        payload = {
            "sub": "user@psp.vn",
            "role": "FINANCE",
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        }
        token = jwt.encode(payload, "wrong-secret", algorithm="HS256")
        with pytest.raises(HTTPException) as exc_info:
            decode_jwt(token, test_settings)
        assert exc_info.value.status_code == 401

    def test_missing_sub(self, test_settings):
        payload = {
            "role": "FINANCE",
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        }
        token = jwt.encode(payload, test_settings.jwt_secret, algorithm=test_settings.jwt_algorithm)
        with pytest.raises(HTTPException) as exc_info:
            decode_jwt(token, test_settings)
        assert exc_info.value.status_code == 401

    def test_missing_role(self, test_settings):
        payload = {
            "sub": "user@psp.vn",
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        }
        token = jwt.encode(payload, test_settings.jwt_secret, algorithm=test_settings.jwt_algorithm)
        with pytest.raises(HTTPException) as exc_info:
            decode_jwt(token, test_settings)
        assert exc_info.value.status_code == 401
