"""Main application entry point.

A Flask-like web application with authentication routes.
"""

from models import User, Post
from utils import hash_password, verify_password, generate_token, validate_email
from config import SECRET_KEY, DEBUG


def authenticate(username: str, password: str) -> bool:
    """Verify user credentials against the database.

    Returns True if valid, False otherwise.
    """
    user = get_user_by_username(username)
    if not user:
        return False
    return verify_password(password, user.hashed_password)


def register(username: str, email: str, password: str) -> User:
    """Register a new user account.

    Validates the email, hashes the password, and creates a User record.
    """
    if not validate_email(email):
        raise ValueError("Invalid email address")
    hashed = hash_password(password)
    user = User(id=0, username=username, email=email, hashed_password=hashed)
    return user


def login(username: str, password: str) -> str:
    """Log in a user and return an auth token.

    Returns a JWT token if credentials are valid.
    """
    if not authenticate(username, password):
        raise ValueError("Invalid credentials")
    token = generate_token(username, SECRET_KEY)
    return token


def get_user_by_username(username: str) -> User | None:
    """Look up a user by their username."""
    # In a real app, this would query the database
    return None


def get_profile(user_id: int) -> dict:
    """Get a user's profile information."""
    return {"user_id": user_id, "posts": [], "comments": []}


DEBUG_MODE = DEBUG
