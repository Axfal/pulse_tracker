"""Local authentication service with secure signup, login, lock screen, and password rotation."""

from __future__ import annotations

import re
from dataclasses import dataclass

from pulse_tracker.core.database import DatabaseManager
from pulse_tracker.core.models import User
from pulse_tracker.core.security import (
    LoginRateLimiter,
    generate_salt,
    generate_vault_key,
    hash_password,
    unwrap_vault_key,
    validate_password_strength,
    verify_password,
    wrap_vault_key,
)


class AuthError(Exception):
    """Raised when local authentication or registration fails."""


@dataclass
class AuthSession:
    """In-memory authenticated user session with unwrapped local vault key."""

    user: User
    vault_key: bytes
    is_locked: bool = False


class AuthService:
    """Handles local user sign up, sign in (by name or username), lock/unlock, and password change."""

    USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db
        self.rate_limiter = LoginRateLimiter()

    def signup(
        self,
        full_name: str,
        username: str,
        password: str,
        confirm_password: str,
        role: str = "Member",
    ) -> AuthSession:
        clean_name = full_name.strip()
        clean_user = username.strip()

        if len(clean_name) < 2:
            raise AuthError("Please enter your full name (at least 2 characters).")
        if not self.USERNAME_RE.match(clean_user):
            raise AuthError(
                "Username must be 3–32 characters using letters, numbers, '.', '_' or '-'."
            )
        if password != confirm_password:
            raise AuthError("Passwords do not match.")

        valid, msg, _ = validate_password_strength(password)
        if not valid:
            raise AuthError(msg)

        if self.db.get_user_auth_row(clean_user) is not None:
            raise AuthError(f"Username '{clean_user}' is already registered locally.")

        salt = generate_salt()
        vault_key = generate_vault_key()
        wrapped_vault = wrap_vault_key(vault_key, password, salt)
        pw_hash = hash_password(password)

        user = self.db.create_user(
            full_name=clean_name,
            username=clean_user,
            password_hash=pw_hash,
            role=role.strip() or "Member",
            encryption_salt=salt,
            wrapped_vault_key=wrapped_vault,
        )
        return AuthSession(user=user, vault_key=vault_key)

    def signin(self, identifier: str, password: str) -> AuthSession:
        clean_id = identifier.strip()
        if not clean_id or not password:
            raise AuthError("Enter your name/username and password.")

        allowed, wait_sec = self.rate_limiter.check_allowed(clean_id)
        if not allowed:
            raise AuthError(f"Too many failed attempts. Please wait {wait_sec}s before retrying.")

        row = self.db.get_user_auth_row(clean_id)
        if row is None or not verify_password(password, str(row["password_hash"])):
            lockout = self.rate_limiter.record_failure(clean_id)
            if lockout:
                raise AuthError(
                    f"Too many failed attempts. Account sign-in paused for {lockout}s."
                )
            raise AuthError("Invalid name/username or password.")

        self.rate_limiter.record_success(clean_id)
        salt = bytes(row["encryption_salt"])
        vault_key = unwrap_vault_key(str(row["wrapped_vault_key"]), password, salt)
        user_id = int(row["id"])
        self.db.update_last_login(user_id)
        user = self.db.get_user_by_id(user_id)
        assert user is not None
        return AuthSession(user=user, vault_key=vault_key)

    def verify_unlock(self, session: AuthSession, password: str) -> bool:
        """Verify password to unlock a locked desktop session."""
        row = self.db.get_user_auth_row(session.user.username)
        if row is None:
            return False
        if verify_password(password, str(row["password_hash"])):
            session.is_locked = False
            return True
        return False

    def change_password(
        self,
        session: AuthSession,
        current_password: str,
        new_password: str,
        confirm_password: str,
    ) -> None:
        """Rotate password while preserving the user's underlying vault key."""
        row = self.db.get_user_auth_row(session.user.username)
        if row is None or not verify_password(current_password, str(row["password_hash"])):
            raise AuthError("Current password is incorrect.")
        if new_password != confirm_password:
            raise AuthError("New passwords do not match.")

        valid, msg, _ = validate_password_strength(new_password)
        if not valid:
            raise AuthError(msg)

        new_salt = generate_salt()
        new_hash = hash_password(new_password)
        new_wrapped = wrap_vault_key(session.vault_key, new_password, new_salt)
        self.db.update_user_credentials(session.user.id, new_hash, new_salt, new_wrapped)
        refreshed = self.db.get_user_by_id(session.user.id)
        if refreshed:
            session.user = refreshed
