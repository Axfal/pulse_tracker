"""Cryptographic primitives, password hashing, envelope encryption, and login rate limiting."""

from __future__ import annotations

import base64
import os
import re
import time
from dataclasses import dataclass, field

import bcrypt
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

PBKDF2_ITERATIONS = 200_000


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt with a fresh per-user salt."""
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash in constant time."""
    if not password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def validate_password_strength(password: str) -> tuple[bool, str, int]:
    """Evaluate password strength.

    Returns (is_valid, feedback_message, score_0_to_4).
    """
    if len(password) < 6:
        return False, "Password must be at least 6 characters long.", 0

    score = 1
    if len(password) >= 8:
        score += 1
    if re.search(r"[A-Z]", password) and re.search(r"[a-z]", password):
        score += 1
    if re.search(r"\d", password) or re.search(r"[^A-Za-z0-9]", password):
        score += 1

    labels = {
        1: "Weak — add uppercase letters or numbers",
        2: "Fair — consider adding numbers or symbols",
        3: "Strong password",
        4: "Very strong password",
    }
    return True, labels.get(score, "Valid password"), score


def generate_salt() -> bytes:
    """Generate a cryptographically random 16-byte KDF salt."""
    return os.urandom(16)


def derive_wrapping_key(password: str, salt: bytes) -> bytes:
    """Derive a Fernet-compatible key from a user password and salt using PBKDF2-HMAC-SHA256."""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=PBKDF2_ITERATIONS,
    )
    return base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8")))


def generate_vault_key() -> bytes:
    """Generate a random Fernet data-encryption key for a user's local vault."""
    return Fernet.generate_key()


def wrap_vault_key(vault_key: bytes, password: str, salt: bytes) -> str:
    """Encrypt the user's vault key with a password-derived wrapping key."""
    wrapping_key = derive_wrapping_key(password, salt)
    token = Fernet(wrapping_key).encrypt(vault_key)
    return token.decode("utf-8")


def unwrap_vault_key(wrapped_key: str, password: str, salt: bytes) -> bytes:
    """Decrypt the user's vault key using their password."""
    wrapping_key = derive_wrapping_key(password, salt)
    try:
        return Fernet(wrapping_key).decrypt(wrapped_key.encode("utf-8"))
    except InvalidToken as exc:
        raise ValueError("Unable to unlock local encryption vault.") from exc


def encrypt_bytes(plaintext: bytes, vault_key: bytes) -> bytes:
    """Encrypt raw bytes using the user's Fernet vault key."""
    return Fernet(vault_key).encrypt(plaintext)


def decrypt_bytes(ciphertext: bytes, vault_key: bytes) -> bytes:
    """Decrypt bytes encrypted with the user's Fernet vault key."""
    return Fernet(vault_key).decrypt(ciphertext)


@dataclass
class LoginRateLimiter:
    """Tracks failed login attempts per username to throttle brute-force attempts."""

    max_attempts: int = 5
    lockout_seconds: int = 30
    _failures: dict[str, list[float]] = field(default_factory=dict)
    _locked_until: dict[str, float] = field(default_factory=dict)

    def check_allowed(self, key: str) -> tuple[bool, int]:
        """Return (allowed, remaining_lockout_seconds)."""
        norm = key.strip().lower()
        now = time.monotonic()
        locked_until = self._locked_until.get(norm, 0.0)
        if locked_until > now:
            return False, max(1, int(locked_until - now))
        if norm in self._locked_until:
            del self._locked_until[norm]
        return True, 0

    def record_failure(self, key: str) -> int:
        """Record a failed attempt and return remaining lockout seconds if triggered."""
        norm = key.strip().lower()
        now = time.monotonic()
        window_start = now - 300.0
        attempts = [ts for ts in self._failures.get(norm, []) if ts >= window_start]
        attempts.append(now)
        self._failures[norm] = attempts
        if len(attempts) >= self.max_attempts:
            self._locked_until[norm] = now + self.lockout_seconds
            self._failures[norm] = []
            return self.lockout_seconds
        return 0

    def record_success(self, key: str) -> None:
        """Clear failure history after successful authentication."""
        norm = key.strip().lower()
        self._failures.pop(norm, None)
        self._locked_until.pop(norm, None)
