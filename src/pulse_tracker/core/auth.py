"""Online-first authentication service with non-expiring persistent session until explicit logout."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from cryptography.fernet import Fernet

from pulse_tracker.config import APP_SLUG, DEFAULT_BACKEND_URL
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
    """Raised when authentication or password rotation fails."""


@dataclass
class AuthSession:
    """In-memory authenticated user session with unwrapped vault key and backend JWT."""

    user: User
    vault_key: bytes
    api_token: str = ""
    api_base_url: str = ""
    is_locked: bool = False


def _machine_session_key() -> bytes:
    """Derive a stable per-machine Fernet key for persisting desktop session vault keys until logout."""
    seed = f"{APP_SLUG}:{platform.node()}:{os.environ.get('USER', os.environ.get('USERNAME', 'user'))}"
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def _post_json(url: str, payload: dict, token: str = "", timeout: float = 10.0) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(raw)
        except Exception:
            body = {"error": raw or f"HTTP {exc.code}"}
        return exc.code, body
    except urllib.error.URLError as exc:
        raise ConnectionError(f"Unable to reach server: {exc.reason}") from exc


class AuthService:
    """Handles online admin-managed Sign In, persistent sessions until logout, lock, and password sync."""

    USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db
        self.rate_limiter = LoginRateLimiter()

    def signin_online(
        self,
        identifier: str,
        password: str,
        server_url: str = DEFAULT_BACKEND_URL,
    ) -> AuthSession:
        """Authenticate online against Next.js + NeonDB backend (users are created by Admin only)."""
        clean_id = identifier.strip()
        base_url = (server_url or DEFAULT_BACKEND_URL).strip().rstrip("/")
        if not clean_id or not password:
            raise AuthError("Enter your username/name and password.")
        if not base_url.startswith(("http://", "https://")):
            raise AuthError("Server URL must start with http:// or https://")

        allowed, wait_sec = self.rate_limiter.check_allowed(clean_id)
        if not allowed:
            raise AuthError(f"Too many failed attempts. Please wait {wait_sec}s before retrying.")

        try:
            status, data = _post_json(
                f"{base_url}/api/auth/login",
                {"identifier": clean_id, "password": password},
                timeout=12.0,
            )
        except ConnectionError:
            raise AuthError(
                "Internet connection is required to sign in. Connect to the internet and try again."
            )

        if status != 200:
            lockout = self.rate_limiter.record_failure(clean_id)
            if lockout:
                raise AuthError(f"Too many failed attempts. Paused for {lockout}s.")
            raise AuthError(str(data.get("error") or "Invalid username or password."))

        self.rate_limiter.record_success(clean_id)
        u_data = data["user"]
        policy = data.get("policy") or {}
        api_token = str(data["token"])

        existing_row = self.db.get_user_auth_row(str(u_data["username"]))
        if existing_row is not None:
            salt = bytes(existing_row["encryption_salt"])
            try:
                vault_key = unwrap_vault_key(
                    str(existing_row["wrapped_vault_key"]), password, salt
                )
            except ValueError:
                # Admin reset password remotely: issue a new wrapped key for future local use
                vault_key = generate_vault_key()
                salt = generate_salt()
            wrapped = wrap_vault_key(vault_key, password, salt)
        else:
            salt = generate_salt()
            vault_key = generate_vault_key()
            wrapped = wrap_vault_key(vault_key, password, salt)

        pw_hash = hash_password(password)
        user, _ = self.db.upsert_remote_user(
            remote_id=int(u_data["id"]),
            full_name=str(u_data["full_name"]),
            username=str(u_data["username"]),
            role=str(u_data.get("role") or "Member"),
            password_hash=pw_hash,
            encryption_salt=salt,
            wrapped_vault_key=wrapped,
            api_token=api_token,
            api_base_url=base_url,
            settings=policy if isinstance(policy, dict) else None,
        )
        # Ensure local wrapped key & salt match
        self.db.update_user_credentials(user.id, pw_hash, salt, wrapped)
        refreshed = self.db.get_user_by_id(user.id) or user

        wrapped_local = Fernet(_machine_session_key()).encrypt(vault_key).decode("utf-8")
        self.db.save_persistent_session(refreshed.id, api_token, base_url, wrapped_local)

        return AuthSession(
            user=refreshed,
            vault_key=vault_key,
            api_token=api_token,
            api_base_url=base_url,
        )

    def restore_persistent_session(self) -> AuthSession | None:
        """Restore the active desktop session across restarts until explicit Sign Out."""
        row = self.db.get_persistent_session()
        if row is None:
            return None
        user = self.db.get_user_by_id(int(row["user_id"]))
        if user is None:
            self.db.clear_persistent_session()
            return None
        try:
            vault_key = Fernet(_machine_session_key()).decrypt(
                str(row["wrapped_vault_local"]).encode("utf-8")
            )
        except Exception:
            self.db.clear_persistent_session()
            return None
        return AuthSession(
            user=user,
            vault_key=vault_key,
            api_token=str(row["api_token"] or user.api_token),
            api_base_url=str(row["api_base_url"] or user.api_base_url),
        )

    def signout_persistent(self) -> None:
        """Explicitly end the persistent desktop session on Sign Out."""
        self.db.clear_persistent_session()

    # Local helpers retained for unit tests / offline verification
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
        """Rotate password locally AND on backend so Admin retains visibility."""
        if new_password != confirm_password:
            raise AuthError("New passwords do not match.")

        valid, msg, _ = validate_password_strength(new_password)
        if not valid:
            raise AuthError(msg)

        if session.api_token and session.api_base_url:
            try:
                status, data = _post_json(
                    f"{session.api_base_url}/api/auth/change-password",
                    {"current_password": current_password, "new_password": new_password},
                    token=session.api_token,
                    timeout=10.0,
                )
            except ConnectionError:
                raise AuthError(
                    "Internet connection is required to change your password so your Admin account stays in sync."
                )
            if status != 200:
                raise AuthError(str(data.get("error") or "Unable to update password on server."))
        else:
            row = self.db.get_user_auth_row(session.user.username)
            if row is None or not verify_password(current_password, str(row["password_hash"])):
                raise AuthError("Current password is incorrect.")

        new_salt = generate_salt()
        new_hash = hash_password(new_password)
        new_wrapped = wrap_vault_key(session.vault_key, new_password, new_salt)
        self.db.update_user_credentials(session.user.id, new_hash, new_salt, new_wrapped)
        refreshed = self.db.get_user_by_id(session.user.id)
        if refreshed:
            session.user = refreshed
