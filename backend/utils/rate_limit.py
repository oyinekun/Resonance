from flask import current_app
from flask import request as flask_request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

# Strict, per-IP limits for authentication endpoints (brute-force protection).
LOGIN_LIMIT = "5/minute"
REFRESH_LIMIT = "10/minute"


def login_key() -> str:
    """Rate-limit key for login: IP + email, so a spray against one account is
    blocked without locking out unrelated users behind the same NAT."""
    try:
        data = flask_request.get_json(silent=True) or {}
        email = str(data.get("email", "")).strip().lower()
    except Exception:
        email = ""
    return f"{get_remote_address()}:{email or 'unknown'}"


# Module-level singleton. Blueprints can use `limiter.limit(...)` as a decorator
# at import time because the object exists before the app is bound.
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["100/minute"],
    strategy="fixed-window",
)


def init_limiter(app):
    """Bind the singleton to the app and configure storage/limits."""
    limiter.init_app(app)
    return limiter