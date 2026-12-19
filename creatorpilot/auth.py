"""User registration, login, PBKDF2 password hashing, and signed session management."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import Cookie, Header, HTTPException

import analytics

SESSION_COOKIE_NAME = "cp_session"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days
PBKDF2_ITERATIONS = 200_000

_auth_lock = threading.RLock()
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_EPHEMERAL_SECRET = secrets.token_hex(32)


def _signing_secret() -> bytes:
    """Return an HMAC key for signed session tokens (consistent across serverless instances when env is set)."""
    raw = (
        os.getenv("SESSION_SECRET")
        or os.getenv("HINDSIGHT_API_KEY")
        or os.getenv("GROQ_API_KEY")
        or _EPHEMERAL_SECRET
    )
    return hashlib.sha256(raw.encode("utf-8")).digest()


def _users_path() -> Path:
    """Keep user accounts adjacent to analytics.DATA_PATH so temp-dir tests and Vercel /tmp stay consistent."""
    return Path(analytics.DATA_PATH).parent / "users.json"


def _load_store() -> dict[str, Any]:
    path = _users_path()
    with _auth_lock:
        if not path.is_file():
            return {"users": [], "sessions": {}, "revoked": {}}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"users": [], "sessions": {}, "revoked": {}}
        users = raw.get("users") if isinstance(raw.get("users"), list) else []
        sessions = raw.get("sessions") if isinstance(raw.get("sessions"), dict) else {}
        revoked = raw.get("revoked") if isinstance(raw.get("revoked"), dict) else {}
        return {"users": users, "sessions": sessions, "revoked": revoked}


def _save_store(store: dict[str, Any]) -> None:
    path = _users_path()
    with _auth_lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(store, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)


def _hash_password(password: str, salt_hex: str | None = None) -> str:
    """Hash a password with PBKDF2-HMAC-SHA256 and a random 16-byte salt."""
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def _verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, iters_str, salt_hex, expected_hex = encoded.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iters = int(iters_str)
        salt = bytes.fromhex(salt_hex)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters)
        return hmac.compare_digest(digest.hex(), expected_hex)
    except Exception:
        return False


def _public_user(user: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": user["id"],
        "name": user["name"],
        "email": user["email"],
    }


def _b64_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64_decode(raw: str) -> bytes:
    pad = "=" * (-len(raw) % 4)
    return base64.urlsafe_b64decode(raw + pad)


def _sign_payload(payload_b64: str) -> str:
    return hmac.new(_signing_secret(), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()


def normalize_email(email: str) -> str:
    cleaned = (email or "").strip().lower()
    if not _EMAIL_RE.match(cleaned):
        raise ValueError("Please enter a valid email address.")
    return cleaned


def register_user(name: str, email: str, password: str) -> dict[str, Any]:
    """Create a new user account and return its public fields."""
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Name is required.")
    clean_email = normalize_email(email)
    if len(password or "") < 6:
        raise ValueError("Password must be at least 6 characters.")

    with _auth_lock:
        store = _load_store()
        if any(u.get("email") == clean_email for u in store["users"]):
            raise HTTPException(status_code=409, detail="An account with this email already exists.")
        next_id = max((int(u.get("id", 0)) for u in store["users"]), default=0) + 1
        user = {
            "id": next_id,
            "name": clean_name,
            "email": clean_email,
            "password_hash": _hash_password(password),
            "created_at": int(time.time()),
        }
        store["users"].append(user)
        _save_store(store)
        return _public_user(user)


def authenticate_user(email: str, password: str) -> dict[str, Any]:
    """Verify email and password, returning the public user dict or raising 401."""
    clean_email = (email or "").strip().lower()
    with _auth_lock:
        store = _load_store()
        user = next((u for u in store["users"] if u.get("email") == clean_email), None)
    if not user or not _verify_password(password or "", str(user.get("password_hash", ""))):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    return _public_user(user)


def create_session(user: dict[str, Any]) -> str:
    """Issue a signed session token and record it in the session store."""
    now = int(time.time())
    exp = now + SESSION_TTL_SECONDS
    jti = secrets.token_hex(12)
    payload = {
        "uid": user["id"],
        "name": user["name"],
        "email": user["email"],
        "exp": exp,
        "jti": jti,
    }
    payload_b64 = _b64_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    token = f"{payload_b64}.{_sign_payload(payload_b64)}"

    with _auth_lock:
        store = _load_store()
        store["sessions"] = {
            k: v for k, v in store["sessions"].items() if int(v.get("expires_at", 0)) > now
        }
        store["revoked"] = {
            k: v for k, v in store.get("revoked", {}).items() if int(v) > now
        }
        store["sessions"][jti] = {"user_id": user["id"], "expires_at": exp}
        _save_store(store)
    return token


def revoke_session(token: str | None) -> None:
    """Revoke a session token on sign-out."""
    if not token or "." not in token:
        return
    payload_b64, sig = token.split(".", 1)
    if not hmac.compare_digest(_sign_payload(payload_b64), sig):
        return
    try:
        payload = json.loads(_b64_decode(payload_b64).decode("utf-8"))
    except Exception:
        return
    jti = str(payload.get("jti") or "")
    exp = int(payload.get("exp", 0))
    if not jti:
        return
    with _auth_lock:
        store = _load_store()
        store["sessions"].pop(jti, None)
        store.setdefault("revoked", {})[jti] = exp
        _save_store(store)


def extract_token(
    session_cookie: str | None,
    authorization: str | None,
) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        bearer = authorization[7:].strip()
        if bearer:
            return bearer
    if session_cookie:
        return session_cookie.strip() or None
    return None


def get_user_for_token(token: str | None) -> dict[str, Any] | None:
    """Verify a signed session token (and check local revocation), returning user or None."""
    if not token or "." not in token:
        return None
    payload_b64, sig = token.split(".", 1)
    if not hmac.compare_digest(_sign_payload(payload_b64), sig):
        return None
    try:
        payload = json.loads(_b64_decode(payload_b64).decode("utf-8"))
    except Exception:
        return None

    now = int(time.time())
    if int(payload.get("exp", 0)) <= now:
        return None
    jti = str(payload.get("jti") or "")
    with _auth_lock:
        store = _load_store()
        if jti and jti in store.get("revoked", {}):
            return None
        user_id = payload.get("uid")
        user = next((u for u in store["users"] if u.get("id") == user_id), None)
        if user:
            return _public_user(user)
    # Fallback to verified signed claims (keeps sessions alive across serverless cold starts).
    if payload.get("uid") is not None and payload.get("email"):
        return {
            "id": payload["uid"],
            "name": str(payload.get("name") or "User"),
            "email": str(payload["email"]),
        }
    return None


def optional_user(
    cp_session: str | None = Cookie(default=None),
    authorization: str | None = Header(default=None),
) -> dict[str, Any] | None:
    """FastAPI dependency returning the current user or None."""
    token = extract_token(cp_session, authorization)
    return get_user_for_token(token)


def require_user(
    cp_session: str | None = Cookie(default=None),
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    """FastAPI dependency enforcing an authenticated session."""
    token = extract_token(cp_session, authorization)
    user = get_user_for_token(token)
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required. Please sign in.")
    return user
