"""Tests for local authentication, bcrypt hashing, vault envelope encryption, and rate limiting."""

from __future__ import annotations

import pytest

from pulse_tracker.core.auth import AuthError, AuthService
from pulse_tracker.core.security import (
    LoginRateLimiter,
    decrypt_bytes,
    encrypt_bytes,
    hash_password,
    validate_password_strength,
    verify_password,
)


def test_bcrypt_hashing_and_verification() -> None:
    pw_hash = hash_password("PulseSecure!99")
    assert pw_hash.startswith("$2")
    assert verify_password("PulseSecure!99", pw_hash) is True
    assert verify_password("WrongPassword", pw_hash) is False


def test_password_strength_rules() -> None:
    ok, _msg, score = validate_password_strength("123")
    assert ok is False and score == 0

    ok2, _msg2, score2 = validate_password_strength("Pulse@2026")
    assert ok2 is True and score2 == 4


def test_signup_signin_by_username_and_fullname(auth_service: AuthService) -> None:
    session = auth_service.signup(
        full_name="Sara Khan",
        username="sara_k",
        password="StrongPass123",
        confirm_password="StrongPass123",
        role="Engineer",
    )
    assert session.user.username == "sara_k"
    assert session.user.full_name == "Sara Khan"

    # Sign in with username (case-insensitive)
    s1 = auth_service.signin("SARA_K", "StrongPass123")
    assert s1.user.id == session.user.id
    assert s1.vault_key == session.vault_key

    # Sign in with Full Name
    s2 = auth_service.signin("Sara Khan", "StrongPass123")
    assert s2.user.id == session.user.id

    # Duplicate username blocked
    with pytest.raises(AuthError):
        auth_service.signup("Sara Two", "sara_k", "StrongPass123", "StrongPass123")


def test_vault_key_preserved_across_password_rotation(auth_service: AuthService) -> None:
    session = auth_service.signup("Ali Raza", "ali_dev", "OldPass123!", "OldPass123!")
    secret_payload = b"sensitive-screenshot-bytes"
    encrypted = encrypt_bytes(secret_payload, session.vault_key)

    auth_service.change_password(session, "OldPass123!", "NewPass456!", "NewPass456!")
    re_signed = auth_service.signin("ali_dev", "NewPass456!")
    assert re_signed.vault_key == session.vault_key
    assert decrypt_bytes(encrypted, re_signed.vault_key) == secret_payload

    assert auth_service.verify_unlock(re_signed, "NewPass456!") is True
    assert auth_service.verify_unlock(re_signed, "OldPass123!") is False


def test_online_signin_and_persistent_session_until_logout(auth_service: AuthService) -> None:
    from unittest.mock import patch

    mock_resp = (
        200,
        {
            "token": "jwt.desktop.token",
            "user": {
                "id": 42,
                "full_name": "Zara Malik",
                "username": "zara_m",
                "role": "Designer",
            },
            "policy": {
                "poll_interval_seconds": 2,
                "idle_threshold_seconds": 90,
                "screenshots_enabled": True,
                "screenshot_min_minutes": 1,
                "screenshot_max_minutes": 10,
            },
        },
    )
    with patch("pulse_tracker.core.auth._post_json", return_value=mock_resp):
        sess = auth_service.signin_online("zara_m", "Secret123!", "https://example.vercel.app")
        assert sess.user.username == "zara_m"
        assert sess.api_token == "jwt.desktop.token"
        assert sess.user.settings["idle_threshold_seconds"] == 90

    # Session persists across app restarts until explicit signout
    restored = auth_service.restore_persistent_session()
    assert restored is not None
    assert restored.user.username == "zara_m"
    assert restored.api_token == "jwt.desktop.token"

    auth_service.signout_persistent()
    assert auth_service.restore_persistent_session() is None


def test_login_rate_limiter_lockout() -> None:
    limiter = LoginRateLimiter(max_attempts=3, lockout_seconds=20)
    for _ in range(2):
        assert limiter.record_failure("tester") == 0
    lockout = limiter.record_failure("tester")
    assert lockout == 20
    allowed, wait_sec = limiter.check_allowed("tester")
    assert allowed is False
    assert wait_sec >= 1
    limiter.record_success("tester")
    assert limiter.check_allowed("tester")[0] is True
