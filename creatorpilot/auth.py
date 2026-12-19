"""User registration, login, PBKDF2 password hashing, and session management."""

from __future__ import annotations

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


def _users_path() -> Path:
    """Keep user accounts adjacent to analytics.DATA_PATH so temp-dir tests stay isolated."""
    return Path(analytics.DATA_PATH).parent / "users.json"


def _load_store() -> dict[str, Any]:
    path = _users_path()
    with _auth_lock:
        if not path.is_file():
            return {"users": [], "sessions": {}}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"users": [], "sessions": {}}
        users = raw.get("users") if isinstance(raw.get("users"), list) else []
        sessions = raw.get("sessions") if isinstance(raw.get("sessions"), dict) else {}
        return {"users": users, "sessions": sessions}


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
    """Issue and persist a new opaque session token."""
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with _auth_lock:
        store = _load_store()
        # Prune expired sessions opportunistically.
        store["sessions"] = {
            k: v for k, v in store["sessions"].items() if int(v.get("expires_at", 0)) > now
        }
        store["sessions"][token] = {
            "user_id": user["id"],
            "expires_at": now + SESSION_TTL_SECONDS,
        }
        _save_store(store)
    return token


def revoke_session(token: str | None) -> None:
    """Delete a session token on sign-out."""
    if not token:
        return
    with _auth_lock:
        store = _load_store()
        if token in store["sessions"]:
            del store["sessions"][token]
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
    """Resolve a session token to a public user dict, or None if missing/expired."""
    if not token:
        return None
    now = int(time.time())
    with _auth_lock:
        store = _load_store()
        sess = store["sessions"].get(token)
        if not sess:
            return None
        if int(sess.get("expires_at", 0)) <= now:
            del store["sessions"][token]
            _save_store(store)
            return None
        user_id = sess.get("user_id")
        user = next((u for u in store["users"] if u.get("id") == user_id), None)
        return _public_user(user) if user else None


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
