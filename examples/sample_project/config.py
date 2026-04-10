"""Application configuration settings."""

DATABASE_URL: str = "sqlite:///app.db"
SECRET_KEY: str = "change-me-in-production"
DEBUG: bool = True
MAX_LOGIN_ATTEMPTS: int = 5
SESSION_TIMEOUT: int = 3600
