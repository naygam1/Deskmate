"""Password hashing helpers. Standard library only, no external deps.

Passwords are stored as `pbkdf2_sha256$<rounds>$<salt_hex>$<hash_hex>`.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

HASH_NAME = "sha256"
PBKDF2_ROUNDS = 240_000
SALT_BYTES = 16


def hash_password(password: str, *, salt: bytes | None = None, rounds: int = PBKDF2_ROUNDS) -> str:
    """Return a salted PBKDF2 hash string for the given password."""
    salt = salt or secrets.token_bytes(SALT_BYTES)
    digest = hashlib.pbkdf2_hmac(HASH_NAME, password.encode("utf-8"), salt, rounds)
    return f"pbkdf2_{HASH_NAME}${rounds}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    """Constant-time check of a password against a stored hash. Never raises."""
    if not password or not stored:
        return False
    try:
        scheme, rounds_s, salt_hex, digest_hex = stored.split("$")
        if scheme != f"pbkdf2_{HASH_NAME}":
            return False
        rounds = int(rounds_s)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (ValueError, AttributeError):
        return False
    candidate = hashlib.pbkdf2_hmac(HASH_NAME, password.encode("utf-8"), salt, rounds)
    return hmac.compare_digest(candidate, expected)


def constant_time_eq(a: str, b: str) -> bool:
    """Compare two strings without leaking length/content through timing."""
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))
