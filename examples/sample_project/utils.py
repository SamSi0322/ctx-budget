"""Utility functions for the application.

Provides password hashing, token generation, and validation helpers.
"""

import hashlib
import hmac
import re
import time


def hash_password(password: str) -> str:
    """Hash a password using SHA-256 with a salt."""
    salt = "fixed_salt_for_demo"
    return hashlib.sha256(f"{salt}{password}".encode()).hexdigest()


def verify_password(password: str, hashed: str) -> bool:
    """Verify a password against its hash."""
    return hmac.compare_digest(hash_password(password), hashed)


def generate_token(username: str, secret: str) -> str:
    """Generate a simple authentication token."""
    payload = f"{username}:{int(time.time())}"
    sig = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}:{sig}"


def validate_email(email: str) -> bool:
    """Validate an email address format."""
    pattern = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"
    return bool(re.match(pattern, email))
