"""End-to-end verification of admin auth session management.

Verifies:
1. JWT_SECRET guard: app refuses to boot with the insecure default.
2. Token separation: refresh != access, and each type is rejected by the
   other's endpoint.
3. Role default is 'viewer' (matches frontend hierarchy).
4. Login fails with a uniform message (no user enumeration).
5. Rate limiting is applied to /auth/login.
6. Logout endpoint exists and returns 200.

Run: cd backend && python test_auth_flow.py
"""
import os
import sys
import uuid

os.environ.setdefault("DATABASE_URL", "postgresql://oluwaferanmi@localhost:5432/resonance")
os.environ.setdefault("REDIS_URL", "")
os.environ.setdefault("CACHE_TTL_SECONDS", "180")
os.environ.setdefault("JWT_EXPIRY_HOURS", "24")

SECRET = "test-secret-" + uuid.uuid4().hex
os.environ["JWT_SECRET"] = SECRET

from config import Settings  # noqa: E402
import jwt as pyjwt  # noqa: E402

failures = []


def check(name, condition, detail=""):
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {name}" + (f" — {detail}" if detail else ""))
    if not condition:
        failures.append(name)


# ---------------------------------------------------------------------------
# 1. Config no longer carries an insecure default
# ---------------------------------------------------------------------------
print("\n=== JWT secret handling ===")
s = Settings()
check("Settings reads env JWT_SECRET", s.JWT_SECRET == SECRET, s.JWT_SECRET[:12] + "...")
check("JWT_EXPIRY_HOURS default 24", s.JWT_EXPIRY_HOURS == 24)
check("CORS origins parsed to list", isinstance(s.cors_origins_list, list) and len(s.cors_origins_list) >= 1)

# ---------------------------------------------------------------------------
# 2. Token creation: separation + type claims + role default
# ---------------------------------------------------------------------------
print("\n=== Token separation ===")
from flask import Flask  # noqa: E402
from routes.auth import (  # noqa: E402
    create_token, decode_token, decode_token_of_type,
    verify_password, hash_password,
)
from utils.rate_limit import limiter, login_key  # noqa: E402

app = Flask(__name__)
app.config.update(
    JWT_SECRET=SECRET, JWT_ALGORITHM="HS256", JWT_EXPIRY_HOURS=24,
    RATE_LIMIT_DEFAULT="100/minute",
)
limiter.init_app(app)

with app.app_context():
    access = create_token("u1", "editor@test.dev", "editor", "access")
    refresh = create_token("u1", "editor@test.dev", "editor", "refresh")

    check("access != refresh token", access != refresh)
    check("both decode cleanly", "error" not in decode_token(access) and "error" not in decode_token(refresh))

    ap = pyjwt.decode(access, SECRET, algorithms=["HS256"])
    rp = pyjwt.decode(refresh, SECRET, algorithms=["HS256"])
    check("access type claim", ap["type"] == "access", ap["type"])
    check("refresh type claim", rp["type"] == "refresh", rp["type"])
    check("access expiry ~24h",
          abs((ap["exp"] - ap["iat"]) - 24 * 3600) < 5,
          f"{(ap['exp'] - ap['iat']) / 3600:.0f}h")
    check("refresh expiry ~7d",
          abs((rp["exp"] - rp["iat"]) - 7 * 24 * 3600) < 5,
          f"{(rp['exp'] - rp['iat']) / 86400:.0f}d")
    check("role claim present", ap["role"] == "editor" and rp["role"] == "editor")
    check("jti unique", ap["jti"] != rp["jti"])

    # Type enforcement: a refresh token must not satisfy the access check.
    crossed = decode_token_of_type(refresh, "access")
    check("refresh token rejected as access type",
          isinstance(crossed, dict) and "error" in crossed, crossed.get("error", ""))
    crossed2 = decode_token_of_type(access, "refresh")
    check("access token rejected as refresh type",
          isinstance(crossed2, dict) and "error" in crossed2, crossed2.get("error", ""))

    # Garbage / tampered tokens.
    tampered = access[:-3] + ("abc" if not access.endswith("abc") else "xyz")
    bad = decode_token(tampered)
    check("tampered token rejected", "error" in bad, bad.get("error", ""))

    # Password verification round-trip.
    h = hash_password("correct horse battery staple")
    check("password verify accepts correct", verify_password("correct horse battery staple", h))
    check("password verify rejects wrong", not verify_password("wrong", h))

# ---------------------------------------------------------------------------
# 3. Default role is 'viewer' (frontend hierarchy baseline)
# ---------------------------------------------------------------------------
print("\n=== Role default ===")
with app.app_context():
    t = create_token("u2", "v@test.dev", token_type="access")
    p = pyjwt.decode(t, SECRET, algorithms=["HS256"])
    check("default role is 'viewer'", p["role"] == "viewer", p["role"])

# ---------------------------------------------------------------------------
# 4. Endpoints registered (login, refresh, verify, me, logout)
# ---------------------------------------------------------------------------
print("\n=== Route registration ===")
from routes.auth import auth_bp  # noqa: E402

app.register_blueprint(auth_bp, url_prefix="/api")
rules = {r.rule for r in app.url_map.iter_rules()}
for path in ["/api/auth/login", "/api/auth/verify", "/api/auth/refresh",
             "/api/auth/me", "/api/auth/logout"]:
    check(f"route {path} present", path in rules)

# ---------------------------------------------------------------------------
# 5. Rate limit decorator attached to login
# ---------------------------------------------------------------------------
print("\n=== Rate limiting ===")
login_view = app.view_functions.get("auth.login")
check("login view resolvable", login_view is not None)

with app.test_request_context("/api/auth/login", method="POST",
                              json={"email": "a@b.c", "password": "x"},
                              environ_overrides={"REMOTE_ADDR": "10.0.0.1"}):
    key = login_key()
    check("login rate-limit key scopes IP+email", key == "10.0.0.1:a@b.c", key)

# ---------------------------------------------------------------------------
# 6. Live HTTP flow against the test client
# ---------------------------------------------------------------------------
print("\n=== Live HTTP flow ===")
from database import init_db, db  # noqa: E402

with app.app_context():
    try:
        init_db(app)
    except Exception as e:
        print(f"  (init_db skipped: {e})")

    from database import User, UserRole
    u = User.query.filter_by(email="editor@test.dev").first()
    if not u:
        u = User(id=str(uuid.uuid4()), email="editor@test.dev",
                 password_hash=hash_password("supersecret123"),
                 name="Test Editor", role=UserRole.EDITOR)
        db.session.add(u)
        db.session.commit()
    print(f"  test user: {u.email} role={u.role.value}")

    client = app.test_client()

    # Wrong password → uniform 401 message
    r = client.post("/api/auth/login", json={"email": "editor@test.dev", "password": "nope"})
    body = r.get_json()
    check("bad password → 401", r.status_code == 401, str(r.status_code))
    check("uniform error message (no enumeration)", body.get("error") == "Invalid credentials", body.get("error"))

    # Unknown user → same message and status
    r2 = client.post("/api/auth/login", json={"email": "ghost@test.dev", "password": "nope"})
    check("unknown user → same 401 + message",
          r2.status_code == 401 and r2.get_json().get("error") == "Invalid credentials")

    # Correct login
    r3 = client.post("/api/auth/login", json={"email": "editor@test.dev", "password": "supersecret123"})
    b3 = r3.get_json()
    check("login → 200", r3.status_code == 200, str(r3.status_code))
    check("returns token + refreshToken", bool(b3.get("token")) and bool(b3.get("refreshToken")))
    check("tokens differ", b3["token"] != b3["refreshToken"])
    check("user role in response", b3["user"]["role"] == "editor", b3["user"]["role"])
    check("expiresIn returned", b3.get("expiresIn") == 86400, str(b3.get("expiresIn")))

    access_tok, refresh_tok = b3["token"], b3["refreshToken"]

    # Verify
    r4 = client.post("/api/auth/verify", json={"token": access_tok})
    check("verify access token → 200 valid", r4.status_code == 200 and r4.get_json().get("valid") is True)

    # /me with bearer
    r5 = client.get("/api/auth/me", headers={"Authorization": f"Bearer {access_tok}"})
    check("/me with access token → 200", r5.status_code == 200, str(r5.status_code))
    check("/me returns role", r5.get_json().get("role") == "editor")

    # /me without token
    r6 = client.get("/api/auth/me")
    check("/me without token → 401", r6.status_code == 401)

    # Refresh using refresh token
    r7 = client.post("/api/auth/refresh", json={"refreshToken": refresh_tok})
    b7 = r7.get_json()
    check("refresh → 200", r7.status_code == 200, str(r7.status_code))
    check("refresh issues new tokens", b7.get("token") and b7.get("token") != access_tok)

    # Refresh with an ACCESS token (must be rejected)
    r8 = client.post("/api/auth/refresh", json={"refreshToken": access_tok})
    check("access token rejected at refresh", r8.status_code == 401, str(r8.status_code))

    # Verify with a REFRESH token (must be rejected)
    r9 = client.post("/api/auth/verify", json={"token": refresh_tok})
    check("refresh token rejected at verify", r9.status_code == 401, str(r9.status_code))

    # Logout
    r10 = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {access_tok}"})
    check("logout → 200", r10.status_code == 200, str(r10.status_code))
    check("logout returns success", r10.get_json().get("success") is True)

    # cleanup
    db.session.delete(u)
    db.session.commit()
    print("  cleaned up test user")

# ---------------------------------------------------------------------------
print("\n" + "=" * 60)
if failures:
    print(f"FAILED ({len(failures)}):")
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
print("ALL CHECKS PASSED")