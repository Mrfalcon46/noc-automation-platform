"""
Unit tests for security utilities: password hashing & JWT token handling.
"""

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)


def test_password_hashing_and_verification():
    raw_password = "SuperSecretPassword123!"
    hashed = hash_password(raw_password)

    assert hashed != raw_password
    assert verify_password(raw_password, hashed) is True
    assert verify_password("WrongPassword", hashed) is False


def test_access_token_creation_and_decoding():
    email = "engineer@noc.local"
    role = "engineer"
    token = create_access_token(subject=email, role=role)

    payload = decode_token(token)
    assert payload is not None
    assert payload["sub"] == email
    assert payload["role"] == role
    assert payload["type"] == "access"
    assert "exp" in payload


def test_refresh_token_creation_and_decoding():
    email = "admin@noc.local"
    token = create_refresh_token(subject=email)

    payload = decode_token(token)
    assert payload is not None
    assert payload["sub"] == email
    assert payload["type"] == "refresh"


def test_invalid_token_decoding():
    invalid_token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.invalid.signature"
    assert decode_token(invalid_token) is None
