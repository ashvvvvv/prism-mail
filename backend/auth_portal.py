import base64
from collections import OrderedDict
from contextvars import ContextVar
import hashlib
import hmac
import sqlite3
import json
import os
import re
import secrets
import threading
import time
from typing import Any, Optional, Tuple
from urllib.parse import quote, unquote, urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from starlette.concurrency import run_in_threadpool

import mcp_oauth
from account_portal_html import render_account
from database import (
    DATA_DIR,
    Domain,
    Mailbox,
    MailboxLabel,
    SessionLocal,
    User,
    UserDomainGrant,
    hash_api_key,
)
from login_themes import render_login_for_edition
from wordmark_assets import FAVICONS_BY_EDITION

COOKIE_NAME = "prism_session"
MCP_PATH_PREFIX = "/mcp"
MCP_CURRENT_USER_ID: ContextVar[Optional[int]] = ContextVar("prism_mcp_current_user_id", default=None)
VALID_PREFIX_MODES = ("random_only", "namespaced_custom")
USERNAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{1,48}$")
DEFAULT_AGENT_POLICY: dict[str, Any] = {
    "allow_send": False,
    "allow_provision": False,
    "allow_triage": True,
    "allow_sync": True,
    "allowed_addresses": [],
}
DEFAULT_ADMIN_CAP: dict[str, Any] = {
    "can_send": True,
    "can_add_external": True,
    "allow_temp_provision": True,
    "allow_agent_send": False,
    "allow_agent_sync": True,
    "allow_agent_triage": True,
    "temp_quota": 20,
    "temp_rate_per_hour": 10,
    "default_temp_ttl_hours": 168,
    "max_temp_ttl_hours": 720,
}
PBKDF2_ITERATIONS = 260_000
VALID_EDITIONS = ("v2", "apple", "editorial", "decode")
VALID_COLOR_MODES = ("light", "dark", "system")
DEFAULT_VARIANTS = {
    "color_mode": "system",
    "v2": "obsidian",
    "apple": "cupertino-light",
    "editorial": "paper",
    "decode": "day",
}

TRUSTED_PROXIES = {
    p.strip()
    for p in os.environ.get("PRISM_TRUSTED_PROXIES", "").split(",")
    if p.strip()
}

# Rate limit state: bucket_key -> list of failed unix timestamps
_RATE_LIMIT_LOCK = threading.Lock()
_FAILED_LOGINS: "OrderedDict[str, list[float]]" = OrderedDict()
_GLOBAL_FAILED_LOGINS: list[float] = []
MAX_FAILED_ATTEMPTS = 8
LOCKOUT_WINDOW_SECONDS = 300
MAX_TRACKED_IPS = 4096

# Durable session revocation is shared across workers and survives restarts.
# Persist PRISM_DATA_DIR across deploys; do not place this file in ephemeral storage.
_REVOKED_SESSIONS_DB = os.path.join(DATA_DIR, ".revoked_sessions.sqlite3")
_REVOCATION_INIT_LOCK = threading.Lock()
_INITIALIZED_REVOCATION_DBS: set[str] = set()


class RevocationStoreUnavailableError(RuntimeError):
    """Raised when the persistent session revocation SQLite store is unavailable."""

PUBLIC_EXACT_PATHS = {
    "/login",
    "/api/auth/login",
    "/favicon.svg",
}


def get_primary_admin(db) -> Optional[User]:
    """Return the first active admin user (falling back to the earliest user row)."""
    admin = (
        db.query(User)
        .filter(func.lower(User.role) == "admin", or_(User.is_active == True, User.is_active.is_(None)))
        .order_by(User.id.asc())
        .first()
    )
    if admin:
        return admin
    return (
        db.query(User)
        .filter(func.lower(User.role) == "admin")
        .order_by(User.id.asc())
        .first()
        or db.query(User).order_by(User.id.asc()).first()
    )


def is_user_admin(user: Optional[User]) -> bool:
    if not user:
        return False
    return (user.role or "").strip().lower() == "admin"


def is_user_active(user: Optional[User]) -> bool:
    if not user:
        return False
    val = getattr(user, "is_active", True)
    return True if val is None else bool(val)


def normalize_namespace(raw: Optional[str], fallback_username: str = "u") -> str:
    """Normalize a username or custom namespace into a DNS/local-part safe prefix segment."""
    src = (raw or "").strip().lower() or (fallback_username or "u").strip().lower()
    cleaned = re.sub(r"[^a-z0-9]+", "-", src).strip("-")
    if not cleaned:
        cleaned = "u"
    return cleaned[:20]


def get_active_ui_prefs(user_id: Optional[int] = None) -> Tuple[str, dict]:
    """Read active ui_edition ('v2' | 'apple' | 'editorial' | 'decode') and color_mode for a user (or primary admin)."""
    with SessionLocal() as db:
        if user_id is not None:
            user = db.query(User).filter(User.id == int(user_id)).first()
        else:
            user = get_primary_admin(db)
        if not user:
            return "v2", dict(DEFAULT_VARIANTS)
        raw = user.settings or {}
        edition = raw.get("ui_edition", "v2")
        if edition not in VALID_EDITIONS:
            edition = "v2"
        variants = dict(DEFAULT_VARIANTS)
        saved_vars = raw.get("ui_variants")
        if isinstance(saved_vars, dict):
            for k in ("v2", "apple", "editorial", "decode", "color_mode"):
                if isinstance(saved_vars.get(k), str) and saved_vars[k]:
                    variants[k] = saved_vars[k]
        if raw.get("color_mode") in VALID_COLOR_MODES:
            variants["color_mode"] = raw["color_mode"]
        elif variants.get("color_mode") not in VALID_COLOR_MODES:
            variants["color_mode"] = "system"
        return edition, variants


def update_active_ui_prefs(
    ui_edition: Optional[str] = None,
    color_mode: Optional[str] = None,
    variant_edition: Optional[str] = None,
    variant: Optional[str] = None,
    user_id: Optional[int] = None,
) -> Tuple[str, dict]:
    """Persist active ui_edition and color_mode into the target user's settings_json."""
    with SessionLocal() as db:
        if user_id is not None:
            user = db.query(User).filter(User.id == int(user_id)).first()
        else:
            user = get_primary_admin(db)
        if not user:
            return "v2", dict(DEFAULT_VARIANTS)
        cfg = dict(user.settings or {})
        if ui_edition in VALID_EDITIONS:
            cfg["ui_edition"] = ui_edition
        elif cfg.get("ui_edition") not in VALID_EDITIONS:
            cfg["ui_edition"] = "v2"

        variants = dict(DEFAULT_VARIANTS)
        if isinstance(cfg.get("ui_variants"), dict):
            variants.update(cfg["ui_variants"])
        if variant_edition in VALID_EDITIONS and variant:
            variants[variant_edition] = variant

        if color_mode in VALID_COLOR_MODES:
            cfg["color_mode"] = color_mode
            variants["color_mode"] = color_mode
        elif cfg.get("color_mode") in VALID_COLOR_MODES:
            variants["color_mode"] = cfg["color_mode"]
        else:
            cfg["color_mode"] = "system"
            variants["color_mode"] = "system"

        cfg["ui_variants"] = variants
        user.settings = cfg
        db.commit()
        return cfg["ui_edition"], variants


def hash_password(plain: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        plain.encode("utf-8"),
        bytes.fromhex(salt),
        PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${dk.hex()}"


def verify_password(plain: str, stored: str) -> bool:
    if not plain or not stored or "$" not in stored:
        return False
    try:
        algo, iter_str, salt, digest_hex = stored.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            plain.encode("utf-8"),
            bytes.fromhex(salt),
            int(iter_str),
        )
        return hmac.compare_digest(dk.hex(), digest_hex)
    except Exception:
        return False


_DUMMY_PASSWORD_HASH = hash_password("PrismConstantTimeDummy#2026")


def _acquire_auth_attempt(
    bucket_key: str,
    detail_msg: str = "登录尝试过于频繁，请 5 分钟后再试",
    max_attempts: int = MAX_FAILED_ATTEMPTS,
) -> None:
    now = time.time()
    with _RATE_LIMIT_LOCK:
        if len(_FAILED_LOGINS) > 2048:
            stale_keys = [
                k for k, ts_list in _FAILED_LOGINS.items()
                if not any(now - t < LOCKOUT_WINDOW_SECONDS for t in ts_list)
            ]
            for k in stale_keys:
                _FAILED_LOGINS.pop(k, None)

        recent = [ts for ts in _FAILED_LOGINS.get(bucket_key, []) if now - ts < LOCKOUT_WINDOW_SECONDS]
        if len(recent) >= max_attempts:
            _FAILED_LOGINS[bucket_key] = recent
            _FAILED_LOGINS.move_to_end(bucket_key)
            raise HTTPException(status_code=429, detail=detail_msg)

        recent.append(now)
        _FAILED_LOGINS[bucket_key] = recent
        _FAILED_LOGINS.move_to_end(bucket_key)
        while len(_FAILED_LOGINS) > MAX_TRACKED_IPS:
            _FAILED_LOGINS.popitem(last=False)


def _clear_auth_attempts(bucket_key: str) -> None:
    with _RATE_LIMIT_LOCK:
        _FAILED_LOGINS.pop(bucket_key, None)


def _ensure_revocations_db_ready(db_path: str) -> None:
    """Initialize WAL mode, table schema and restrictive file mode once per DB path."""
    abs_path = os.path.abspath(db_path)
    if abs_path in _INITIALIZED_REVOCATION_DBS and os.path.isfile(abs_path):
        return
    with _REVOCATION_INIT_LOCK:
        if abs_path in _INITIALIZED_REVOCATION_DBS and os.path.isfile(abs_path):
            return
        os.makedirs(os.path.dirname(abs_path) or ".", exist_ok=True)
        conn = sqlite3.connect(abs_path, timeout=5.0)
        try:
            conn.execute("PRAGMA busy_timeout = 5000")
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.execute("CREATE TABLE IF NOT EXISTS revoked (sig TEXT PRIMARY KEY, expires INTEGER NOT NULL)")
            conn.execute("CREATE INDEX IF NOT EXISTS ix_revoked_expires ON revoked (expires)")
            conn.commit()
        finally:
            conn.close()
        if os.name != "nt":
            for suffix in ("", "-wal", "-shm"):
                p = abs_path + suffix
                if os.path.exists(p):
                    try:
                        os.chmod(p, 0o600)
                    except OSError:
                        pass
        _INITIALIZED_REVOCATION_DBS.add(abs_path)


def _revoke_session_token(token: Optional[str]) -> None:
    if not token or "." not in token:
        return
    b64, sig = token.split(".", 1)
    if not b64 or len(b64) > 4096 or len(sig) != 64 or not all(c in "0123456789abcdefABCDEF" for c in sig):
        return
    try:
        raw = base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4))
        expires = int(json.loads(raw.decode("utf-8")).get("exp", 0))
    except (ValueError, TypeError, UnicodeError):
        return
    now_ts = int(time.time())
    if expires < now_ts:
        return
    db_path = os.path.abspath(_REVOKED_SESSIONS_DB)
    try:
        _ensure_revocations_db_ready(db_path)
        conn = sqlite3.connect(db_path, timeout=5.0)
        try:
            conn.execute("PRAGMA busy_timeout = 5000")
            with conn:
                conn.execute("INSERT OR REPLACE INTO revoked(sig, expires) VALUES (?, ?)", (sig, expires))
                conn.execute("DELETE FROM revoked WHERE expires < ?", (now_ts,))
        finally:
            conn.close()
    except (sqlite3.Error, OSError) as exc:
        raise RevocationStoreUnavailableError("Session revocation database unavailable") from exc


def _is_session_sig_revoked(sig: str) -> bool:
    if not sig or len(sig) > 128:
        return False
    db_path = os.path.abspath(_REVOKED_SESSIONS_DB)
    try:
        _ensure_revocations_db_ready(db_path)
        conn = sqlite3.connect(db_path, timeout=5.0)
        try:
            conn.execute("PRAGMA busy_timeout = 5000")
            row = conn.execute(
                "SELECT 1 FROM revoked WHERE sig = ? AND expires >= ? LIMIT 1",
                (sig, int(time.time())),
            ).fetchone()
            return row is not None
        finally:
            conn.close()
    except (sqlite3.Error, OSError) as exc:
        raise RevocationStoreUnavailableError("Session revocation database unavailable") from exc


def generate_api_key() -> str:
    return f"pm_live_{secrets.token_hex(24)}"


def mask_api_key(key: Optional[str]) -> str:
    if not key:
        return ""
    if len(key) <= 14:
        return f"{key[:4]}••••{key[-2:]}"
    return f"{key[:8]}••••••••••••{key[-6:]}"


def _fully_unquote(val: str, max_rounds: int = 3) -> str:
    cur = val
    for _ in range(max_rounds):
        nxt = unquote(cur)
        if nxt == cur:
            break
        cur = nxt
    return cur


def safe_next_url(raw: Optional[str], fallback: Optional[str] = None) -> str:
    if not fallback:
        ed, _ = get_active_ui_prefs()
        fallback = f"/{ed}/"
    if not raw:
        return fallback
    val = raw.strip()
    if not val:
        return fallback

    decoded_val = _fully_unquote(val).strip()
    for candidate in (val, decoded_val):
        if (
            not candidate
            or "\\" in candidate
            or any(ord(c) < 0x20 or (0x7F <= ord(c) <= 0x9F) for c in candidate)
        ):
            return fallback
        parsed_c = urlsplit(candidate)
        if parsed_c.scheme or parsed_c.netloc:
            return fallback
        if not candidate.startswith("/") or candidate.startswith("//") or parsed_c.path.startswith("//"):
            return fallback

    parsed = urlsplit(val)
    decoded_path = _fully_unquote(parsed.path).strip()
    if (
        not decoded_path.startswith("/")
        or decoded_path.startswith("//")
        or "\\" in decoded_path
        or any(ord(c) < 0x20 or (0x7F <= ord(c) <= 0x9F) for c in decoded_path)
    ):
        return fallback

    norm_parts: list[str] = []
    for seg in decoded_path.split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            if norm_parts:
                norm_parts.pop()
        else:
            norm_parts.append(seg)
    norm_path = "/" + "/".join(norm_parts)
    if decoded_path.endswith("/") and norm_path != "/":
        norm_path += "/"

    blocked_prefixes = ("/login", "/logout", "/api/auth/logout", "/deepseek", "/spatial")
    for check_p in (parsed.path, decoded_path, norm_path):
        if any(check_p == p or check_p.startswith(p + "/") for p in blocked_prefixes):
            return fallback
    if val == "/" or (norm_path == "/" and not parsed.query and not parsed.fragment):
        return fallback
    return val


def _signing_key(user: User) -> bytes:
    return f"{user.session_secret}:{user.password_hash[:32]}".encode("utf-8")


def create_session_token(user: User, ttl_seconds: int = 30 * 86400) -> str:
    now = int(time.time())
    payload = {
        "u": user.username,
        "uid": user.id,
        "iat": now,
        "exp": now + ttl_seconds,
        "jti": secrets.token_hex(8),
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(_signing_key(user), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def verify_session_token(token: Optional[str], user: User) -> bool:
    if not token or "." not in token or not user or not user.session_secret or not user.password_hash:
        return False
    try:
        b64, sig = token.split(".", 1)
        expected_sig = hmac.new(_signing_key(user), b64.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return False
        # Avoid an SQLite lookup for each invalid, unsigned cookie.
        if _is_session_sig_revoked(sig):
            return False
        pad = "=" * (-len(b64) % 4)
        data = json.loads(base64.urlsafe_b64decode(b64 + pad).decode("utf-8"))
        if int(data.get("exp", 0)) < int(time.time()):
            return False
        if int(data.get("uid", -1)) != user.id:
            return False
        return True
    except RevocationStoreUnavailableError:
        raise
    except Exception:
        return False


def ensure_user_auth_ready() -> None:
    """Ensure primary admin user has password_hash, session_secret, api_key, and api_key_hash initialized."""
    with SessionLocal() as db:
        user = get_primary_admin(db)
        if not user:
            user = User(
                username="admin",
                display_name="个人管理员",
                email=os.environ.get("PRISM_ADMIN_EMAIL", "admin@example.com"),
                role="admin",
                is_active=True,
            )
            db.add(user)
            db.commit()
            db.refresh(user)

        changed = False
        if not user.username:
            user.username = "admin"
            changed = True
        if not user.role:
            user.role = "admin"
            changed = True
        if getattr(user, "is_active", None) is None:
            user.is_active = True
            changed = True
        if not user.session_secret:
            user.session_secret = secrets.token_hex(32)
            changed = True
        if not user.api_key:
            user.api_key = generate_api_key()
            changed = True
        expected_hash = hash_api_key(user.api_key)
        if expected_hash and getattr(user, "api_key_hash", "") != expected_hash:
            user.api_key_hash = expected_hash
            changed = True
        if not user.password_hash:
            init_pw = os.environ.get("PRISM_INIT_PASSWORD") or f"Prism#{secrets.token_urlsafe(9)}"
            user.password_hash = hash_password(init_pw)
            changed = True
            cred_file = os.path.join(DATA_DIR, ".initial_admin_credentials")
            try:
                fd = os.open(cred_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump({"username": user.username, "initial_password": init_pw}, f, ensure_ascii=False)
                try:
                    os.chmod(cred_file, 0o600)
                except Exception:
                    pass
            except Exception:
                pass

        if changed:
            db.commit()


def _effective_trusted_proxies() -> set[str]:
    env_val = os.environ.get("PRISM_TRUSTED_PROXIES", "")
    from_env = {p.strip() for p in env_val.split(",") if p.strip()}
    return TRUSTED_PROXIES | from_env


def _client_ip(request: Request) -> str:
    peer_ip = request.client.host if request.client and request.client.host else "unknown"
    trusted = _effective_trusted_proxies()
    if peer_ip in trusted:
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            parts = [p.strip() for p in xff.split(",") if p.strip()]
            for candidate in reversed(parts):
                if candidate not in trusted:
                    return candidate[:128]
        x_real = request.headers.get("x-real-ip", "").strip()
        if x_real:
            return x_real[:128]
    return peer_ip[:128]


def _is_https(request: Request) -> bool:
    peer_ip = request.client.host if request.client and request.client.host else ""
    if peer_ip in _effective_trusted_proxies():
        proto = request.headers.get("x-forwarded-proto", "")
        if proto:
            return proto.split(",")[0].strip().lower() == "https"
    return request.url.scheme == "https"


def _allowed_cors_origins() -> set[str]:
    return {
        o.strip().lower().rstrip("/")
        for o in os.environ.get("PRISM_CORS_ORIGINS", "").split(",")
        if o.strip().rstrip("/")
    }


def _is_origin_allowed(origin: str, request: Request) -> bool:
    if not origin:
        return True
    raw = origin.strip()
    if not raw:
        return False
    norm_origin = raw.lower().rstrip("/")
    if not norm_origin:
        return False
    parsed = urlsplit(norm_origin)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    if parsed.path or parsed.query or parsed.fragment or "@" in parsed.netloc:
        return False
    if norm_origin in _allowed_cors_origins():
        return True
    host_hdr = request.headers.get("host", "").strip().lower()
    if not host_hdr or parsed.netloc.lower() != host_hdr:
        return False
    if _is_https(request) and parsed.scheme != "https":
        return False
    return True


def _normalize_origin_value(raw: str) -> Optional[str]:
    val = (raw or "").strip()
    if not val or val.lower() == "null":
        return None
    if any(ord(c) <= 0x20 or ord(c) >= 0x7F for c in val):
        return None
    norm = val.rstrip("/")
    parsed = urlsplit(norm)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https") or not parsed.netloc:
        return None
    if parsed.path or parsed.query or parsed.fragment or "@" in parsed.netloc:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    host = (parsed.hostname or "").lower()
    if not host:
        return None
    host_fmt = f"[{host}]" if ":" in host else host
    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        port = None
    return f"{scheme}://{host_fmt}:{port}" if port is not None else f"{scheme}://{host_fmt}"


def _allowed_mcp_public_origins() -> set[str]:
    allowed: set[str] = set()
    for raw in os.environ.get("PRISM_PUBLIC_ORIGIN", "").split(","):
        norm = _normalize_origin_value(raw)
        if norm:
            allowed.add(norm)
    return allowed


def _is_mcp_path(path: str) -> bool:
    return path == MCP_PATH_PREFIX or path.startswith(MCP_PATH_PREFIX + "/")


def _is_mcp_origin_allowed(origin: str) -> bool:
    norm = _normalize_origin_value(origin)
    if not norm:
        return False
    if norm in _allowed_mcp_public_origins():
        return True
    parsed = urlsplit(norm)
    if parsed.scheme == "http" and (parsed.hostname or "").lower() in ("localhost", "127.0.0.1", "::1"):
        return True
    return False


def _parse_host_header(raw_host: str) -> Optional[Tuple[str, Optional[int]]]:
    val = (raw_host or "").strip()
    if not val or any(ord(c) <= 0x20 or ord(c) >= 0x7F for c in val):
        return None
    if any(bad in val for bad in ("/", "\\", "@", "?", "#")):
        return None
    try:
        parsed = urlsplit(f"http://{val}")
        port = parsed.port
    except ValueError:
        return None
    host = (parsed.hostname or "").lower()
    if not host:
        return None
    return host, port


def _is_mcp_host_allowed(request: Request) -> bool:
    host_hdr = request.headers.get("host", "").strip()
    if not host_hdr:
        return False
    parsed_host = _parse_host_header(host_hdr)
    if not parsed_host:
        return False
    req_host, req_port = parsed_host
    public_origins = _allowed_mcp_public_origins()
    if not public_origins:
        return True
    if req_host in ("localhost", "127.0.0.1", "::1"):
        return True
    peer = request.client.host if request.client and request.client.host else ""
    if req_host == "testserver" and peer == "testclient":
        return True
    for pub in public_origins:
        p = urlsplit(pub)
        pub_host = (p.hostname or "").lower()
        pub_port = p.port
        if req_host == pub_host and (pub_port is None or req_port is None or req_port == pub_port):
            return True
    return False


def _is_api_key_path_allowed(path: str, method: str) -> bool:
    if path == "/api/agent" or path.startswith("/api/agent/"):
        return True
    if method == "POST":
        prefix = "/api/external-mailboxes/"
        suffix = "/sync"
        if path.startswith(prefix) and path.endswith(suffix):
            mb_seg = path[len(prefix):-len(suffix)]
            if mb_seg.isascii() and mb_seg.isdigit():
                return True
    if path in ("/docs", "/openapi.json", "/redoc") or path.startswith("/docs/"):
        return True
    return False


def _apply_security_headers(response, path: str) -> None:
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if _is_mcp_path(path):
        response.headers.setdefault("Cache-Control", "no-store")
    if "Content-Security-Policy" not in response.headers:
        if (
            path == "/v2"
            or path.startswith("/v2/")
            or path == "/apple"
            or path.startswith("/apple/")
            or path == "/editorial"
            or path.startswith("/editorial/")
            or path == "/decode"
            or path.startswith("/decode/")
        ):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; "
                "script-src 'self'; "
                "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                "font-src 'self' data: https://fonts.gstatic.com; "
                "img-src 'self' data: blob: https: http:; "
                "connect-src 'self'; "
                "object-src 'none'; "
                "base-uri 'self'; "
                "frame-ancestors 'none'; "
                "form-action 'self'"
            )
        elif path in ("/login", "/account", "/ui", "/ui/", "/logout"):
            response.headers["Content-Security-Policy"] = (
                "frame-ancestors 'none'; object-src 'none'; base-uri 'self'"
            )


def _extract_strict_bearer_token(request: Request) -> str:
    """Extract strictly Authorization: Bearer <token> (ignores X-API-Key and cookies)."""
    auth = request.headers.get("authorization", "").strip()
    if len(auth) > 7 and auth[:7].lower() == "bearer ":
        return auth[7:].strip()
    return ""


def _extract_session_uid(token: Optional[str]) -> Optional[int]:
    if not token or "." not in token:
        return None
    b64, sig = token.split(".", 1)
    if not b64 or len(b64) > 4096 or len(sig) != 64:
        return None
    try:
        pad = "=" * (-len(b64) % 4)
        data = json.loads(base64.urlsafe_b64decode(b64 + pad).decode("utf-8"))
        uid = int(data.get("uid", -1))
        return uid if uid > 0 else None
    except Exception:
        return None


def _lookup_user_by_api_key(db, token: str) -> Optional[User]:
    clean = (token or "").strip()
    if not clean or len(clean) > 512:
        return None
    digest = hash_api_key(clean)
    if not digest:
        return None
    candidates = db.query(User).filter(User.api_key_hash == digest).all()
    for u in candidates:
        if u.api_key and u.password_hash and is_user_active(u) and hmac.compare_digest(clean, u.api_key):
            return u
    # Fallback for rows whose api_key was mutated via raw SQL without refreshing api_key_hash
    legacy = (
        db.query(User)
        .filter(User.api_key != "", or_(User.api_key_hash == "", User.api_key_hash.is_(None)))
        .all()
    )
    for u in legacy:
        if u.api_key and u.password_hash and is_user_active(u) and hmac.compare_digest(clean, u.api_key):
            u.api_key_hash = digest
            try:
                db.commit()
            except Exception:
                db.rollback()
            return u
    return None


def _authenticate_mcp_bearer(token: str) -> Optional[int]:
    if not token:
        return None
    with SessionLocal() as db:
        user = _lookup_user_by_api_key(db, token)
        if not user:
            return None
        return int(user.id)


def get_current_user_id(request: Optional[Request]) -> Optional[int]:
    if request is None:
        return None
    uid = getattr(request.state, "user_id", None)
    if uid is not None:
        return int(uid)
    uid = getattr(request.state, "api_key_user_id", None)
    if uid is not None:
        return int(uid)
    return None


def require_current_user(request: Request, db) -> User:
    uid = get_current_user_id(request)
    if uid is None:
        raise HTTPException(status_code=401, detail="未登录或鉴权凭证无效")
    user = db.query(User).filter(User.id == uid).first()
    if not user or not is_user_active(user):
        raise HTTPException(status_code=401, detail="账号不存在或已被禁用")
    return user


def require_admin_user(request: Request, db, *, session_only: bool = True) -> User:
    user = require_current_user(request, db)
    if not is_user_admin(user):
        raise HTTPException(status_code=403, detail="仅管理员可执行此操作")
    if session_only and getattr(request.state, "auth_type", "") == "api_key":
        raise HTTPException(status_code=403, detail="API Key 无法访问管理员接口")
    return user


def owned_mailbox_filter(user: User):
    if is_user_admin(user):
        return or_(Mailbox.owner_id == user.id, Mailbox.owner_id.is_(None))
    return Mailbox.owner_id == user.id


def owned_user_id_filter(col, user: User):
    if is_user_admin(user):
        return or_(col == user.id, col.is_(None))
    return col == user.id


def get_user_accessible_mailbox_ids(db, user: User) -> list[int]:
    rows = db.query(Mailbox.id).filter(owned_mailbox_filter(user)).all()
    return [int(r[0]) for r in rows]


def get_authenticated_agent_user_id(request: Optional[Request] = None) -> Optional[int]:
    if request is not None:
        uid = getattr(request.state, "api_key_user_id", None)
        if uid is not None:
            return int(uid)
    return MCP_CURRENT_USER_ID.get()


def get_authenticated_agent_user(request: Optional[Request] = None) -> Optional[User]:
    uid = get_authenticated_agent_user_id(request)
    if uid is None:
        return None
    with SessionLocal() as db:
        user = db.query(User).filter(User.id == uid).first()
        if user is not None and is_user_active(user):
            _ = (user.id, user.username, user.email, user.role, user.is_active, user.settings_json, user.api_key)
            db.expunge(user)
            return user
        return None


def _extract_bearer_or_api_key(request: Request) -> str:
    auth = request.headers.get("authorization", "").strip()
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    x_key = request.headers.get("x-api-key", "").strip()
    if x_key:
        return x_key
    return ""


def check_request_auth(request: Request) -> Tuple[bool, str]:
    with SessionLocal() as db:
        token_hdr = _extract_bearer_or_api_key(request)
        if token_hdr:
            api_user = _lookup_user_by_api_key(db, token_hdr)
            if api_user is not None:
                request.state.user_id = int(api_user.id)
                request.state.api_key_user_id = int(api_user.id)
                request.state.is_admin = is_user_admin(api_user)
                return True, "api_key"

        cookie_val = request.cookies.get(COOKIE_NAME)
        if cookie_val:
            uid = _extract_session_uid(cookie_val)
            sess_user = db.query(User).filter(User.id == uid).first() if uid is not None else None
            if sess_user is not None and is_user_active(sess_user) and verify_session_token(cookie_val, sess_user):
                request.state.user_id = int(sess_user.id)
                request.state.is_admin = is_user_admin(sess_user)
                return True, "session"

        return False, ""


def _set_session_cookie(response, token: str, max_age: int, secure: bool) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=max_age,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
    )


class LoginPayload(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=200)
    remember: bool = Field(True)
    next: Optional[str] = Field(None)


class ChangePasswordPayload(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=200)
    new_password: str = Field(..., min_length=10, max_length=200)
    new_username: Optional[str] = Field(None, max_length=50)


class RevealApiKeyPayload(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=200)


class UiSettingsPayload(BaseModel):
    ui_edition: Optional[str] = Field(None)
    color_mode: Optional[str] = Field(None)
    variant_edition: Optional[str] = Field(None)
    variant: Optional[str] = Field(None)


def _coerce_policy_bool(val: Any, default: bool) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        low = val.strip().lower()
        if low in ("1", "true", "yes", "on"):
            return True
        if low in ("0", "false", "no", "off", ""):
            return False
    return bool(val)


def normalize_agent_policy(raw: Any) -> dict[str, Any]:
    """Normalize agent_policy dict with fail-closed defaults for send/provision."""
    if not isinstance(raw, dict):
        return {
            "allow_send": DEFAULT_AGENT_POLICY["allow_send"],
            "allow_provision": DEFAULT_AGENT_POLICY["allow_provision"],
            "allow_triage": DEFAULT_AGENT_POLICY["allow_triage"],
            "allow_sync": DEFAULT_AGENT_POLICY["allow_sync"],
            "allowed_addresses": [],
        }

    raw_allowed = raw.get("allowed_addresses")
    if isinstance(raw_allowed, str):
        candidates = re.split(r"[\r\n,;]+", raw_allowed)
    elif isinstance(raw_allowed, (list, tuple, set)):
        candidates = [str(a) for a in raw_allowed]
    else:
        candidates = []

    allowed_clean: list[str] = []
    seen_addrs: set[str] = set()
    for entry in candidates:
        addr = entry.strip().lower()
        if addr and addr not in seen_addrs:
            seen_addrs.add(addr)
            allowed_clean.append(addr)

    return {
        "allow_send": _coerce_policy_bool(raw.get("allow_send"), DEFAULT_AGENT_POLICY["allow_send"]),
        "allow_provision": _coerce_policy_bool(raw.get("allow_provision"), DEFAULT_AGENT_POLICY["allow_provision"]),
        "allow_triage": _coerce_policy_bool(raw.get("allow_triage"), DEFAULT_AGENT_POLICY["allow_triage"]),
        "allow_sync": _coerce_policy_bool(raw.get("allow_sync"), DEFAULT_AGENT_POLICY["allow_sync"]),
        "allowed_addresses": allowed_clean,
    }


def _coerce_cap_int(val: Any, default: int, lo: int, hi: int) -> int:
    try:
        n = int(val)
    except (TypeError, ValueError):
        n = default
    return max(lo, min(hi, n))


def normalize_admin_cap(raw: Any, is_admin: bool = False) -> dict[str, Any]:
    """Normalize admin-enforced capability ceiling for a member user."""
    if is_admin:
        return {
            "can_send": True,
            "can_add_external": True,
            "allow_temp_provision": True,
            "allow_agent_send": True,
            "allow_agent_sync": True,
            "allow_agent_triage": True,
            "temp_quota": 500,
            "temp_rate_per_hour": 100,
            "default_temp_ttl_hours": 168,
            "max_temp_ttl_hours": 8760,
        }
    src = raw if isinstance(raw, dict) else {}
    max_ttl = _coerce_cap_int(src.get("max_temp_ttl_hours"), DEFAULT_ADMIN_CAP["max_temp_ttl_hours"], 1, 8760)
    def_ttl = _coerce_cap_int(src.get("default_temp_ttl_hours"), DEFAULT_ADMIN_CAP["default_temp_ttl_hours"], 1, max_ttl)
    return {
        "can_send": _coerce_policy_bool(src.get("can_send"), DEFAULT_ADMIN_CAP["can_send"]),
        "can_add_external": _coerce_policy_bool(src.get("can_add_external"), DEFAULT_ADMIN_CAP["can_add_external"]),
        "allow_temp_provision": _coerce_policy_bool(src.get("allow_temp_provision"), DEFAULT_ADMIN_CAP["allow_temp_provision"]),
        "allow_agent_send": _coerce_policy_bool(src.get("allow_agent_send"), DEFAULT_ADMIN_CAP["allow_agent_send"]),
        "allow_agent_sync": _coerce_policy_bool(src.get("allow_agent_sync"), DEFAULT_ADMIN_CAP["allow_agent_sync"]),
        "allow_agent_triage": _coerce_policy_bool(src.get("allow_agent_triage"), DEFAULT_ADMIN_CAP["allow_agent_triage"]),
        "temp_quota": _coerce_cap_int(src.get("temp_quota"), DEFAULT_ADMIN_CAP["temp_quota"], 0, 500),
        "temp_rate_per_hour": _coerce_cap_int(src.get("temp_rate_per_hour"), DEFAULT_ADMIN_CAP["temp_rate_per_hour"], 0, 100),
        "default_temp_ttl_hours": def_ttl,
        "max_temp_ttl_hours": max_ttl,
    }


def get_admin_cap(user: Optional[User] = None, user_id: Optional[int] = None) -> dict[str, Any]:
    if user is not None:
        raw = (user.settings or {}).get("admin_cap")
        return normalize_admin_cap(raw, is_admin=is_user_admin(user))
    with SessionLocal() as db:
        u = db.query(User).filter(User.id == int(user_id)).first() if user_id is not None else get_primary_admin(db)
        if not u:
            return normalize_admin_cap(None, is_admin=False)
        return normalize_admin_cap((u.settings or {}).get("admin_cap"), is_admin=is_user_admin(u))


def compute_effective_agent_policy(user: User) -> dict[str, Any]:
    """Return user's `agent_policy` intersected with admin-enforced `admin_cap`."""
    raw_cfg = user.settings or {}
    pol = normalize_agent_policy(raw_cfg.get("agent_policy"))
    if is_user_admin(user):
        return pol
    cap = normalize_admin_cap(raw_cfg.get("admin_cap"), is_admin=False)
    return {
        "allow_send": bool(pol["allow_send"] and cap["can_send"] and cap["allow_agent_send"]),
        "allow_provision": bool(pol["allow_provision"] and cap["allow_temp_provision"]),
        "allow_triage": bool(pol["allow_triage"] and cap["allow_agent_triage"]),
        "allow_sync": bool(pol["allow_sync"] and cap["allow_agent_sync"]),
        "allowed_addresses": list(pol["allowed_addresses"]),
    }


def get_user_temp_grants(db, user: User) -> list[dict[str, Any]]:
    if is_user_admin(user):
        doms = db.query(Domain).filter(Domain.is_external == False).order_by(Domain.id.asc()).all()
        return [
            {
                "domain_id": d.id,
                "domain_name": d.name,
                "allow_temp": True,
                "prefix_mode": "namespaced_custom",
                "namespace": normalize_namespace("", user.username or "admin"),
            }
            for d in doms
        ]
    rows = (
        db.query(UserDomainGrant, Domain)
        .join(Domain, UserDomainGrant.domain_id == Domain.id)
        .filter(
            UserDomainGrant.user_id == user.id,
            UserDomainGrant.allow_temp == True,
            Domain.is_external == False,
        )
        .order_by(Domain.id.asc())
        .all()
    )
    return [
        {
            "domain_id": d.id,
            "domain_name": d.name,
            "allow_temp": True,
            "prefix_mode": g.prefix_mode if g.prefix_mode in VALID_PREFIX_MODES else "random_only",
            "namespace": normalize_namespace(g.namespace, user.username or "u"),
        }
        for g, d in rows
    ]


def get_user_temp_usage(db, user: User) -> dict[str, int]:
    cap = get_admin_cap(user=user)
    active_count = (
        db.query(Mailbox)
        .filter(owned_mailbox_filter(user), Mailbox.is_temp == True, Mailbox.is_external == False)
        .count()
    )
    return {"active_count": int(active_count), "quota": int(cap["temp_quota"])}


def build_user_capabilities(user: User, grants: list[dict[str, Any]]) -> dict[str, Any]:
    adm = is_user_admin(user)
    cap = get_admin_cap(user=user)
    return {
        "can_manage_users": adm,
        "can_manage_domains": adm,
        "can_create_permanent_mailbox": adm,
        "can_create_temp_mailbox": bool(adm or (cap["allow_temp_provision"] and len(grants) > 0)),
        "can_send": bool(adm or cap["can_send"]),
        "can_add_external": bool(adm or cap["can_add_external"]),
    }


def seed_default_user_labels(db, user: User) -> None:
    defaults = [
        {"name": "常用邮箱", "icon": "Inbox", "color": "#6366f1", "sort_order": 1},
        {"name": "临时邮箱", "icon": "Clock", "color": "#f59e0b", "sort_order": 2},
    ]
    for item in defaults:
        exists = (
            db.query(MailboxLabel.id)
            .filter(MailboxLabel.user_id == user.id, MailboxLabel.name == item["name"])
            .first()
        )
        if not exists:
            db.add(MailboxLabel(user_id=user.id, **item))
    cfg = dict(user.settings or {})
    cfg["default_labels_initialized"] = True
    user.settings = cfg


def get_agent_policy(user_id: Optional[int] = None) -> dict[str, Any]:
    """Return effective agent policy (intersected with admin_cap for non-admins)."""
    with SessionLocal() as db:
        if user_id is not None:
            user = db.query(User).filter(User.id == int(user_id)).first()
        else:
            user = get_primary_admin(db)
        if not user or not is_user_active(user):
            return {
                "allow_send": False,
                "allow_provision": False,
                "allow_triage": False,
                "allow_sync": False,
                "allowed_addresses": [],
            }
        return compute_effective_agent_policy(user)


def update_agent_policy(policy_raw: dict[str, Any], user_id: Optional[int] = None) -> dict[str, Any]:
    normalized = normalize_agent_policy(policy_raw)
    with SessionLocal() as db:
        if user_id is not None:
            user = db.query(User).filter(User.id == int(user_id)).first()
        else:
            user = get_primary_admin(db)
        if not user:
            return normalized
        cfg = dict(user.settings or {})
        cfg["agent_policy"] = normalized
        user.settings = cfg
        db.commit()
        return normalized


LOGOUT_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>退出登录 · PrismMail</title>
  <link rel="icon" type="image/svg+xml" href="/favicon.svg" />
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      min-height: 100vh; background: #09090b; color: #f4f4f5;
      font-family: "Inter", "PingFang SC", system-ui, sans-serif;
      display: flex; align-items: center; justify-content: center; padding: 20px;
    }
    .card {
      width: 100%; max-width: 360px; background: #111115;
      border: 1px solid rgba(255,255,255,0.1); border-radius: 16px;
      padding: 28px 24px; text-align: center;
    }
    h1 { font-size: 18px; font-weight: 600; margin-bottom: 8px; }
    p { font-size: 13px; color: #a1a1aa; margin-bottom: 22px; }
    .actions { display: flex; gap: 10px; justify-content: center; }
    .btn {
      height: 38px; padding: 0 18px; border-radius: 10px; border: none;
      font-size: 13px; font-weight: 600; cursor: pointer; text-decoration: none;
      display: inline-flex; align-items: center; justify-content: center;
    }
    .btn-danger { background: #e11d48; color: #fff; }
    .btn-ghost { background: rgba(255,255,255,0.06); color: #e4e4e7; border: 1px solid rgba(255,255,255,0.12); }
  </style>
</head>
<body>
  <div class="card">
    <h1>退出 PrismMail 登录</h1>
    <p>确认清除当前设备上的登录会话吗？</p>
    <div class="actions">
      <a class="btn btn-ghost" href="/">取消</a>
      <button type="button" class="btn btn-danger" id="confirmLogoutBtn">确认退出</button>
    </div>
  </div>
  <script>
    document.getElementById('confirmLogoutBtn').addEventListener('click', async () => {
      await fetch('/api/auth/logout', { method: 'POST', headers: { 'X-Requested-With': 'PrismMail' } });
      window.location.href = '/login';
    });
  </script>
</body>
</html>
"""


def can_send_via_agent(user: User) -> bool:
    """Shared admin ceiling. The user's REST key and each OAuth grant opt in separately."""
    cap = get_admin_cap(user=user)
    return cap["can_send"] and cap["allow_agent_send"]


def register_auth_middleware_and_routes(app: FastAPI) -> None:
    ensure_user_auth_ready()
    oauth = mcp_oauth.configured_server()
    if oauth:
        oauth.install(app, COOKIE_NAME, can_send=can_send_via_agent)

    def on_oauth_origin(request: Request) -> bool:
        if oauth is None or not _is_https(request):
            return False
        parsed = _parse_host_header(request.headers.get("host", ""))
        if not parsed:
            return False
        host, port = parsed
        host_fmt = f"[{host}]" if ":" in host else host
        req_host = f"{host_fmt}:{port}" if port not in (None, 443) else host_fmt
        return req_host == oauth.host

    @app.middleware("http")
    async def auth_gate_middleware(request: Request, call_next):
        path = request.url.path
        request.state.auth_type = ""
        request.state.user_id = None
        request.state.api_key_user_id = None
        request.state.is_admin = False

        async def _finish(resp):
            _apply_security_headers(resp, path)
            if oauth and (path.startswith("/oauth/") or path in mcp_oauth.PUBLIC_PATHS):
                resp.headers["Cache-Control"] = "no-store"
                # Keep Origin on the same-site consent form POST, never send the
                # authorization request as a referrer to a third-party callback.
                resp.headers["Referrer-Policy"] = "same-origin" if path == mcp_oauth.CONSENT_PATH else "no-referrer"
            return resp

        if oauth and (path in mcp_oauth.PUBLIC_PATHS or path in (
            mcp_oauth.CONSENT_PATH, mcp_oauth.APPROVE_PATH,
        )):
            if not on_oauth_origin(request):
                return await _finish(JSONResponse({"error": "invalid_request"}, status_code=400))
            if path in mcp_oauth.PUBLIC_PATHS:
                # These endpoints authenticate OAuth clients, never browser cookies.
                if path == "/oauth/register" and request.method == "POST":
                    try:
                        _acquire_auth_attempt(
                            "mcp-register:" + _client_ip(request),
                            max_attempts=mcp_oauth.MAX_REGISTER_ATTEMPTS,
                        )
                    except HTTPException:
                        return await _finish(JSONResponse(
                            {"error": "temporarily_unavailable"}, status_code=429,
                            headers={"Retry-After": str(LOCKOUT_WINDOW_SECONDS)},
                        ))
                return await _finish(await call_next(request))

        if oauth and path.startswith("/.well-known/"):
            if not on_oauth_origin(request):
                return await _finish(JSONResponse({"error": "invalid_request"}, status_code=400))
            return await _finish(JSONResponse({"error": "not_found"}, status_code=404))

        if _is_mcp_path(path):
            origin_hdr = request.headers.get("origin")
            if origin_hdr is not None:
                if not _is_mcp_origin_allowed(origin_hdr):
                    return await _finish(
                        JSONResponse(status_code=403, content={"detail": "Forbidden Origin for /mcp"})
                    )
            if not _is_mcp_host_allowed(request):
                return await _finish(
                    JSONResponse(status_code=403, content={"detail": "Forbidden Host for /mcp"})
                )

            if request.method == "OPTIONS" and origin_hdr is not None:
                preflight_resp = Response(
                    status_code=204,
                    headers={
                        "Access-Control-Allow-Origin": origin_hdr.strip(),
                        "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS",
                        "Access-Control-Allow-Headers": "Authorization, Content-Type, Accept, Mcp-Session-Id, MCP-Protocol-Version",
                        "Vary": "Origin",
                    },
                )
                return await _finish(preflight_resp)

            bearer_token = _extract_strict_bearer_token(request)
            is_oauth = oauth is not None and bearer_token.startswith("pm_at_")
            access = None
            if is_oauth:
                access = await run_in_threadpool(oauth.authenticate, bearer_token) if on_oauth_origin(request) else None
                user_id = access.user_id if access else None
            else:
                user_id = await run_in_threadpool(_authenticate_mcp_bearer, bearer_token) if bearer_token else None
            if user_id is None:
                return await _finish(
                    JSONResponse(
                        status_code=401,
                        content={"detail": (
                            "MCP 端点需要有效的 Bearer 凭据" if oauth else
                            "MCP 端点仅接受有效的 Authorization: Bearer <API_KEY> 鉴权"
                        )},
                        headers={"WWW-Authenticate": oauth.challenge if oauth else "Bearer"},
                    )
                )

            request.state.auth_type = "oauth" if is_oauth else "api_key"
            request.state.user_id = user_id
            if not is_oauth:
                request.state.api_key_user_id = user_id
            ctx_token = MCP_CURRENT_USER_ID.set(user_id)
            access_ctx = mcp_oauth.CURRENT_ACCESS.set(access)
            try:
                resp = await call_next(request)
            finally:
                mcp_oauth.CURRENT_ACCESS.reset(access_ctx)
                MCP_CURRENT_USER_ID.reset(ctx_token)

            if "access-control-allow-credentials" in resp.headers:
                del resp.headers["access-control-allow-credentials"]
            if origin_hdr is not None:
                resp.headers["Access-Control-Allow-Origin"] = origin_hdr.strip()
                resp.headers.setdefault("Vary", "Origin")
            return await _finish(resp)

        if path in PUBLIC_EXACT_PATHS:
            if request.method in ("POST", "PUT", "PATCH", "DELETE"):
                if "origin" in request.headers:
                    origin = request.headers.get("origin", "")
                    if not origin.strip() or not _is_origin_allowed(origin, request):
                        return await _finish(
                            JSONResponse(status_code=403, content={"detail": "CSRF validation failed: cross-origin request"})
                        )
                if request.headers.get("x-requested-with", "").strip().lower() != "prismmail":
                    return await _finish(
                        JSONResponse(
                            status_code=403,
                            content={"detail": "CSRF validation failed: missing X-Requested-With header"},
                        )
                    )
            return await _finish(await call_next(request))

        try:
            authed, auth_type = check_request_auth(request)
        except RevocationStoreUnavailableError:
            return await _finish(
                JSONResponse(
                    status_code=503,
                    content={"detail": "会话状态存储暂时不可用，请稍后重试"},
                    headers={"Retry-After": "3"},
                )
            )
        if authed:
            request.state.auth_type = auth_type
            if auth_type == "api_key" and not _is_api_key_path_allowed(path, request.method):
                return await _finish(
                    JSONResponse(
                        status_code=403,
                        content={"detail": "API Key 仅限访问 /api/agent/* 自动化接口"},
                    )
                )
            if auth_type == "session" and request.method in ("POST", "PUT", "PATCH", "DELETE"):
                if oauth and path == mcp_oauth.APPROVE_PATH and request.method == "POST":
                    # Native consent form: require the exact issuer and a one-time,
                    # session-bound CSRF ticket verified in McpOAuth.decide.
                    if request.headers.get("origin") != oauth.issuer:
                        return await _finish(JSONResponse({"error": "access_denied"}, status_code=403))
                    return await _finish(await call_next(request))
                if "origin" in request.headers:
                    origin = request.headers.get("origin", "")
                    if not origin.strip() or not _is_origin_allowed(origin, request):
                        return await _finish(
                            JSONResponse(status_code=403, content={"detail": "CSRF validation failed: invalid Origin"})
                        )
                if request.headers.get("x-requested-with", "").strip().lower() != "prismmail":
                    return await _finish(
                        JSONResponse(
                            status_code=403,
                            content={"detail": "CSRF validation failed: missing X-Requested-With header"},
                        )
                    )
            return await _finish(await call_next(request))

        # Unauthenticated API or OpenAPI schema requests -> strict 401 JSON
        if path.startswith("/api/") or path == "/openapi.json":
            return await _finish(
                JSONResponse(
                    status_code=401,
                    content={
                        "detail": "未登录或鉴权凭证无效，请先访问 /login 登录，或在请求头携带 Authorization: Bearer <API_KEY>"
                    },
                    headers={"WWW-Authenticate": "Bearer"},
                )
            )

        # Static sub-assets (.js/.css/.png/.jpg/.woff2) if requested directly without session -> 401
        lower_p = path.lower()
        if any(lower_p.endswith(ext) for ext in (".js", ".css", ".map", ".png", ".jpg", ".jpeg", ".webp", ".woff2", ".ico")):
            return await _finish(JSONResponse(status_code=401, content={"detail": "Authentication required"}))

        # Any browser page navigation -> 302 to /login
        full_target = path + (f"?{request.url.query}" if request.url.query else "")
        return await _finish(RedirectResponse(url=f"/login?next={quote(full_target, safe='/')}", status_code=302))

    @app.get("/favicon.svg", include_in_schema=False)
    def serve_favicon_svg():
        edition, _ = get_active_ui_prefs()
        svg = FAVICONS_BY_EDITION.get(edition, FAVICONS_BY_EDITION["v2"])
        return Response(content=svg, media_type="image/svg+xml", headers={"Cache-Control": "no-cache"})

    @app.get("/login", include_in_schema=False)
    def login_page(request: Request, next: Optional[str] = None):
        try:
            authed, _ = check_request_auth(request)
        except RevocationStoreUnavailableError:
            return JSONResponse(
                status_code=503,
                content={"detail": "会话状态存储暂时不可用，请稍后重试"},
                headers={"Retry-After": "3"},
            )
        edition, variants = get_active_ui_prefs(user_id=get_current_user_id(request) if authed else None)
        target = safe_next_url(next, fallback=f"/{edition}/")
        if authed:
            return RedirectResponse(url=target, status_code=302)
        return HTMLResponse(render_login_for_edition(edition, variants))

    @app.get("/account", include_in_schema=False)
    def account_page(request: Request):
        edition, variants = get_active_ui_prefs(user_id=get_current_user_id(request))
        return HTMLResponse(
            render_account(edition, variants["color_mode"]),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/settings/ui", tags=["Settings"])
    def api_get_ui_settings(request: Request):
        uid = get_current_user_id(request)
        edition, variants = get_active_ui_prefs(user_id=uid)
        return {
            "ui_edition": edition,
            "color_mode": variants.get("color_mode", "system"),
            "variants": variants,
        }

    @app.post("/api/settings/ui", tags=["Settings"])
    def api_update_ui_settings(payload: UiSettingsPayload, request: Request):
        uid = get_current_user_id(request)
        edition, variants = update_active_ui_prefs(
            ui_edition=payload.ui_edition,
            color_mode=payload.color_mode,
            variant_edition=payload.variant_edition,
            variant=payload.variant,
            user_id=uid,
        )
        return {
            "status": "ok",
            "ui_edition": edition,
            "color_mode": variants.get("color_mode", "system"),
            "variants": variants,
            "redirect": f"/{edition}/",
        }

    @app.post("/api/auth/login", tags=["Auth"])
    def api_login(payload: LoginPayload, request: Request):
        ip = _client_ip(request)
        _acquire_auth_attempt(ip, detail_msg="登录尝试过于频繁，请 5 分钟后再试")

        raw_username = (payload.username or "").strip()
        with SessionLocal() as db:
            user = (
                db.query(User)
                .filter(func.lower(User.username) == raw_username.lower())
                .order_by(User.id.asc())
                .first()
            )
            target_hash = user.password_hash if (user and user.password_hash) else _DUMMY_PASSWORD_HASH
            password_ok = verify_password(payload.password, target_hash)
            if not (user and password_ok):
                raise HTTPException(status_code=401, detail="用户名或密码不正确")
            if not is_user_active(user):
                raise HTTPException(status_code=403, detail="该账号已被管理员禁用")

            _clear_auth_attempts(ip)
            ttl = 30 * 86400 if payload.remember else 12 * 3600
            token = create_session_token(user, ttl_seconds=ttl)
            logged_in_uid = int(user.id)

        edition, _ = get_active_ui_prefs(user_id=logged_in_uid)
        resp = JSONResponse({
            "status": "ok",
            "redirect": safe_next_url(payload.next, fallback=f"/{edition}/"),
        })
        _set_session_cookie(resp, token=token, max_age=ttl, secure=_is_https(request))
        return resp

    @app.post("/api/auth/logout", tags=["Auth"])
    def api_logout(request: Request):
        cookie_val = request.cookies.get(COOKIE_NAME)
        if cookie_val:
            try:
                _revoke_session_token(cookie_val)
            except RevocationStoreUnavailableError:
                return JSONResponse(
                    status_code=503,
                    content={"detail": "会话状态存储暂时不可用，请稍后重试"},
                    headers={"Retry-After": "3"},
                )
        resp = JSONResponse({"status": "logged_out"})
        resp.delete_cookie(
            key=COOKIE_NAME,
            path="/",
            httponly=True,
            samesite="lax",
            secure=_is_https(request),
        )
        return resp

    @app.get("/logout", include_in_schema=False)
    def browser_logout():
        return HTMLResponse(LOGOUT_HTML)

    @app.get("/api/auth/me", tags=["Auth"])
    def api_auth_me(request: Request):
        with SessionLocal() as db:
            user = require_current_user(request, db)
            edition, variants = get_active_ui_prefs(user_id=user.id)
            grants = get_user_temp_grants(db, user)
            usage = get_user_temp_usage(db, user)
            raw_pol = normalize_agent_policy((user.settings or {}).get("agent_policy"))
            eff_pol = compute_effective_agent_policy(user)
            adm_cap = get_admin_cap(user=user)
            return {
                "id": user.id,
                "username": user.username,
                "display_name": user.display_name,
                "email": user.email,
                "role": user.role or "member",
                "is_admin": is_user_admin(user),
                "is_active": is_user_active(user),
                "api_key": None,
                "api_key_masked": mask_api_key(user.api_key),
                "mcp_oauth_resource": oauth.resource if oauth else None,
                "gemini_send_available": bool(oauth and oauth.gemini_send and can_send_via_agent(user)),
                "ui_edition": edition,
                "variants": variants,
                "agent_policy": raw_pol,
                "effective_agent_policy": eff_pol,
                "admin_cap": adm_cap,
                "temp_grants": grants,
                "temp_usage": usage,
                "capabilities": build_user_capabilities(user, grants),
            }

    @app.post("/api/auth/reveal-api-key", tags=["Auth"])
    def api_reveal_key(payload: RevealApiKeyPayload, request: Request):
        reauth_key = f"reauth:{_client_ip(request)}"
        _acquire_auth_attempt(reauth_key, detail_msg="密码验证尝试过于频繁，请 5 分钟后再试")
        with SessionLocal() as db:
            user = require_current_user(request, db)
            target_hash = user.password_hash or _DUMMY_PASSWORD_HASH
            if not verify_password(payload.current_password, target_hash):
                raise HTTPException(status_code=400, detail="当前密码验证未通过")
            _clear_auth_attempts(reauth_key)
            return {"status": "ok", "api_key": user.api_key}

    @app.post("/api/auth/password", tags=["Auth"])
    def api_change_password(payload: ChangePasswordPayload, request: Request):
        reauth_key = f"reauth:{_client_ip(request)}"
        _acquire_auth_attempt(reauth_key, detail_msg="密码验证尝试过于频繁，请 5 分钟后再试")
        with SessionLocal() as db:
            user = require_current_user(request, db)
            target_hash = user.password_hash or _DUMMY_PASSWORD_HASH
            if not verify_password(payload.current_password, target_hash):
                raise HTTPException(status_code=400, detail="当前密码验证未通过")
            _clear_auth_attempts(reauth_key)

            if payload.new_username and payload.new_username.strip():
                cand_u = payload.new_username.strip()
                if not USERNAME_RE.match(cand_u):
                    raise HTTPException(status_code=400, detail="用户名格式无效（需 2–49 位字母、数字或 ._-）")
                conflict = (
                    db.query(User.id)
                    .filter(func.lower(User.username) == cand_u.lower(), User.id != user.id)
                    .first()
                )
                if conflict:
                    raise HTTPException(status_code=409, detail="该用户名已被占用")
                user.username = cand_u
            user.password_hash = hash_password(payload.new_password)
            user.session_secret = secrets.token_hex(32)
            db.commit()
            db.refresh(user)
            new_token = create_session_token(user, ttl_seconds=30 * 86400)
            updated_username = user.username
            primary_adm = get_primary_admin(db)
            is_primary_adm = bool(is_user_admin(user) and primary_adm and primary_adm.id == user.id)

        # Rotating the signing key already invalidates every prior session.
        # Keep persisted revocations until their TTL expires.
        if is_primary_adm:
            cred_file = os.path.join(DATA_DIR, ".initial_admin_credentials")
            try:
                if os.path.isfile(cred_file):
                    os.remove(cred_file)
            except Exception:
                pass

        resp = JSONResponse({"status": "updated", "username": updated_username})
        _set_session_cookie(resp, token=new_token, max_age=30 * 86400, secure=_is_https(request))
        return resp

    @app.post("/api/auth/rotate-api-key", tags=["Auth"])
    def api_rotate_key(request: Request):
        with SessionLocal() as db:
            user = require_current_user(request, db)
            user.api_key = generate_api_key()
            user.api_key_hash = hash_api_key(user.api_key)
            db.commit()
            return {"status": "rotated", "api_key": user.api_key}
