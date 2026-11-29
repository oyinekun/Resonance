from flask import Blueprint, request, jsonify, current_app
import logging
import jwt
import bcrypt
from datetime import datetime, timezone, timedelta
from typing import Optional
from functools import wraps

from database import db, User, UserRole
from utils.rate_limit import limiter, login_key

auth_bp = Blueprint("auth", __name__)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Token helpers
# ---------------------------------------------------------------------------

# Refresh tokens live longer than access tokens so a session survives an
# access-token expiry without re-entering the password.
REFRESH_TOKEN_DAYS = 7
ACCESS_TOKEN_TYPE = "access"
REFRESH_TOKEN_TYPE = "refresh"


def get_jwt_secret() -> str:
    secret = current_app.config.get("JWT_SECRET")
    if not secret or secret == "dev-secret":
        raise RuntimeError(
            "JWT_SECRET must be set to a strong value. Refusing to sign tokens "
            "with the development default."
        )
    return secret


def get_jwt_algorithm() -> str:
    return current_app.config.get("JWT_ALGORITHM", "HS256")


def get_jwt_expiry_hours() -> int:
    return current_app.config.get("JWT_EXPIRY_HOURS", 24)


def get_refresh_expiry_seconds() -> int:
    return REFRESH_TOKEN_DAYS * 24 * 3600


def create_token(
    user_id: str,
    email: str,
    role: str = "viewer",
    token_type: str = ACCESS_TOKEN_TYPE,
    expires_seconds: Optional[int] = None,
) -> str:
    """Create a JWT token. `token_type` distinguishes access from refresh."""
    if expires_seconds is None:
        expires_seconds = (
            get_refresh_expiry_seconds()
            if token_type == REFRESH_TOKEN_TYPE
            else get_jwt_expiry_hours() * 3600
        )

    payload = {
        "user_id": user_id,
        "email": email,
        "role": role,
        "type": token_type,
        "exp": datetime.now(timezone.utc) + timedelta(seconds=expires_seconds),
        "iat": datetime.now(timezone.utc),
        "jti": f"{user_id}-{datetime.now(timezone.utc).timestamp()}",
    }
    return jwt.encode(payload, get_jwt_secret(), algorithm=get_jwt_algorithm())


def decode_token(token: str) -> dict:
    """Decode and validate JWT token.

    Returns the payload dict, or a dict carrying an "error" key.
    """
    try:
        return jwt.decode(token, get_jwt_secret(), algorithms=[get_jwt_algorithm()])
    except jwt.ExpiredSignatureError:
        return {"error": "Token expired"}
    except jwt.InvalidTokenError as e:
        return {"error": f"Invalid token: {str(e)}"}


def decode_token_of_type(token: str, expected_type: str) -> dict:
    """Decode and enforce the token type, so a refresh token cannot be used
    as an access token and vice versa."""
    payload = decode_token(token)
    if isinstance(payload, dict) and "error" in payload:
        return payload

    if payload.get("type") != expected_type:
        return {"error": f"Invalid token type, expected {expected_type}"}

    return payload


def verify_password(password: str, hashed: str) -> bool:
    """Verify password against hash."""
    return bcrypt.checkpw(password.encode(), hashed.encode())


def hash_password(password: str) -> str:
    """Hash password."""
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def extract_bearer_token() -> Optional[str]:
    """Pull a bearer token from the Authorization header, if present."""
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header.replace("Bearer ", "", 1).strip()
    return None


# ---------------------------------------------------------------------------
# Login / refresh / verify / me
# ---------------------------------------------------------------------------

@auth_bp.route("/auth/login", methods=["POST"])
@auth_bp.route("/api/auth/login", methods=["POST"])
@limiter.limit("5/minute", key_func=login_key)
def login():
    """User login. Rate limited to 5 attempts/minute/IP."""
    try:
        data = request.get_json() or {}
        email = data.get("email", "").strip().lower()
        password = data.get("password", "")

        if not email or not password:
            return jsonify({"error": "Email and password required"}), 400

        user = User.query.filter_by(email=email).first()

        # Uniform failure message — avoids user enumeration.
        if not user or not verify_password(password, user.password_hash):
            logger.warning(f"Failed login attempt for: {email}")
            return jsonify({"error": "Invalid credentials"}), 401

        user.last_login = datetime.now(timezone.utc)
        db.session.commit()

        access_token = create_token(
            user.id, user.email, user.role.value, ACCESS_TOKEN_TYPE
        )
        refresh_token = create_token(
            user.id, user.email, user.role.value, REFRESH_TOKEN_TYPE
        )

        return jsonify({
            "token": access_token,
            "refreshToken": refresh_token,
            "user": {
                "id": user.id,
                "email": user.email,
                "name": user.name,
                "role": user.role.value,
            },
            "expiresIn": get_jwt_expiry_hours() * 3600,
        })

    except Exception as e:
        logger.error(f"Login error: {e}")
        return jsonify({"error": "Login failed", "message": str(e)}), 500


@auth_bp.route("/auth/verify", methods=["POST"])
@auth_bp.route("/api/auth/verify", methods=["POST"])
def verify():
    """Verify JWT token."""
    try:
        data = request.get_json() or {}
        token = data.get("token", "") or extract_bearer_token()

        if not token:
            return jsonify({"error": "No token provided"}), 400

        payload = decode_token_of_type(token, ACCESS_TOKEN_TYPE)
        if "error" in payload:
            return jsonify({"valid": False, "error": payload["error"]}), 401

        user = User.query.get(payload.get("user_id"))
        if not user:
            return jsonify({"valid": False, "error": "User not found"}), 401

        return jsonify({
            "valid": True,
            "user": {
                "id": user.id,
                "email": user.email,
                "name": user.name,
                "role": user.role.value,
            },
        })

    except Exception as e:
        logger.error(f"Token verification error: {e}")
        return jsonify({"error": "Verification failed", "message": str(e)}), 500


@auth_bp.route("/auth/refresh", methods=["POST"])
@auth_bp.route("/api/auth/refresh", methods=["POST"])
@limiter.limit("10/minute")
def refresh():
    """Refresh access token using a refresh token."""
    try:
        data = request.get_json() or {}
        refresh_token = data.get("refreshToken", "") or extract_bearer_token()

        if not refresh_token:
            return jsonify({"error": "No refresh token provided"}), 400

        payload = decode_token_of_type(refresh_token, REFRESH_TOKEN_TYPE)
        if "error" in payload:
            return jsonify({"error": payload["error"]}), 401

        user = User.query.get(payload.get("user_id"))
        if not user:
            return jsonify({"error": "User not found"}), 401

        new_token = create_token(
            user.id, user.email, user.role.value, ACCESS_TOKEN_TYPE
        )
        new_refresh = create_token(
            user.id, user.email, user.role.value, REFRESH_TOKEN_TYPE
        )

        return jsonify({
            "token": new_token,
            "refreshToken": new_refresh,
            "expiresIn": get_jwt_expiry_hours() * 3600,
        })

    except Exception as e:
        logger.error(f"Refresh error: {e}")
        return jsonify({"error": "Refresh failed", "message": str(e)}), 500


@auth_bp.route("/auth/me", methods=["GET"])
@auth_bp.route("/api/auth/me", methods=["GET"])
def me():
    """Get current user info."""
    token = extract_bearer_token()

    if not token:
        return jsonify({"error": "No token provided"}), 401

    payload = decode_token_of_type(token, ACCESS_TOKEN_TYPE)
    if "error" in payload:
        return jsonify({"error": payload["error"]}), 401

    user = User.query.get(payload.get("user_id"))
    if not user:
        return jsonify({"error": "User not found"}), 404

    return jsonify({
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role.value,
    })


@auth_bp.route("/auth/logout", methods=["POST"])
@auth_bp.route("/api/auth/logout", methods=["POST"])
def logout():
    """Logout.

    JWTs are stateless, so there is no server-side session to destroy here.
    The client drops its tokens; this endpoint exists so the frontend has a
    real URL to hit (and a place to add token-revocation lists later).
    """
    token = extract_bearer_token()
    if token:
        payload = decode_token_of_type(token, ACCESS_TOKEN_TYPE)
        if "error" not in payload:
            logger.info(f"Logout: {payload.get('email')}")

    return jsonify({"success": True, "message": "Logged out"}), 200


# ---------------------------------------------------------------------------
# Decorators
# ---------------------------------------------------------------------------

def require_auth(f):
    """Decorator to require a valid access token."""
    @wraps(f)
    def decorated(*args, **kwargs):
        token = extract_bearer_token()

        if not token:
            return jsonify({"error": "Authentication required"}), 401

        payload = decode_token_of_type(token, ACCESS_TOKEN_TYPE)
        if "error" in payload:
            return jsonify({"error": payload["error"]}), 401

        request.current_user = payload
        return f(*args, **kwargs)

    return decorated


def require_role(*roles):
    """Decorator to require specific role."""
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            token = extract_bearer_token()

            if not token:
                return jsonify({"error": "Authentication required"}), 401

            payload = decode_token_of_type(token, ACCESS_TOKEN_TYPE)
            if "error" in payload:
                return jsonify({"error": payload["error"]}), 401

            user_role = payload.get("role", "viewer")
            if user_role not in roles:
                logger.warning(
                    f"403: user {payload.get('email')} role={user_role} "
                    f"attempted {request.method} {request.path}"
                )
                return jsonify({"error": "Insufficient permissions"}), 403

            request.current_user = payload
            return f(*args, **kwargs)

        return decorated
    return decorator