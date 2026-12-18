"""Multi-user temporary mailbox engine, prefix resolution, history archival, and admin routes."""

from datetime import datetime, timedelta, timezone
import re
import secrets
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from auth_portal import (
    DEFAULT_AGENT_POLICY,
    USERNAME_RE,
    VALID_PREFIX_MODES,
    generate_api_key,
    get_admin_cap,
    get_primary_admin,
    get_user_temp_grants,
    hash_password,
    is_user_active,
    is_user_admin,
    normalize_admin_cap,
    normalize_agent_policy,
    normalize_namespace,
    owned_mailbox_filter,
    require_admin_user,
    require_current_user,
    seed_default_user_labels,
)
from database import (
    Domain,
    Mail,
    Mailbox,
    MailboxGroup,
    MailboxHistory,
    MailboxLabel,
    MailboxLabelMapping,
    User,
    UserDomainGrant,
    hash_api_key,
)

TEMP_PREFIX_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
RESERVED_PREFIXES = frozenset({
    "admin", "administrator", "root", "postmaster", "abuse", "webmaster",
    "hostmaster", "mail", "mailer-daemon", "noreply", "no-reply", "support",
    "help", "info", "contact", "security", "billing", "sales", "service",
    "hr", "ceo", "cto", "cfo", "founder", "team", "hello", "hi", "vip",
    "ai", "bot", "system", "sysadmin", "ops", "dev", "me", "i", "www",
    "ftp", "smtp", "imap", "pop", "api", "auth", "login", "privacy",
    "legal", "dmca", "dmarc", "spf", "dkim", "news", "newsletter", "press",
})

_TEMP_RATE_LOCK = threading.Lock()
_TEMP_CREATE_TIMESTAMPS: Dict[int, List[float]] = {}
_TEMP_RATE_WINDOW_SEC = 3600.0


class TempMailboxPolicyError(PermissionError):
    """Raised when a temp mailbox action violates user grant, cap, or prefix policy."""


class TempMailboxRateLimitError(PermissionError):
    """Raised when a user exceeds hourly temp mailbox creation rate limit."""


class TempMailboxConflictError(ValueError):
    """Raised when a target mailbox address already exists or is reserved in another user's history."""


class TempMailboxNotFoundError(LookupError):
    """Raised when a requested domain or mailbox is missing."""


def reset_temp_rate_limiter() -> None:
    """Clear in-memory hourly creation timestamps (for tests)."""
    with _TEMP_RATE_LOCK:
        _TEMP_CREATE_TIMESTAMPS.clear()


def _rand_token(length: int) -> str:
    return "".join(secrets.choice(TEMP_PREFIX_ALPHABET) for _ in range(length))


def _check_temp_rate(user_id: int, limit_per_hour: int) -> None:
    if limit_per_hour <= 0:
        raise TempMailboxRateLimitError("RATE_LIMITED: 管理员已将您的每小时临时邮箱创建上限设为 0")
    now = time.time()
    cutoff = now - _TEMP_RATE_WINDOW_SEC
    with _TEMP_RATE_LOCK:
        recent = [ts for ts in _TEMP_CREATE_TIMESTAMPS.get(user_id, []) if ts >= cutoff]
        _TEMP_CREATE_TIMESTAMPS[user_id] = recent
        if len(recent) >= limit_per_hour:
            raise TempMailboxRateLimitError(
                f"RATE_LIMITED: 每小时最多创建 {limit_per_hour} 个临时邮箱，请稍后再试"
            )


def _record_temp_rate(user_id: int) -> None:
    now = time.time()
    cutoff = now - _TEMP_RATE_WINDOW_SEC
    with _TEMP_RATE_LOCK:
        recent = [ts for ts in _TEMP_CREATE_TIMESTAMPS.get(user_id, []) if ts >= cutoff]
        recent.append(now)
        _TEMP_CREATE_TIMESTAMPS[user_id] = recent


def is_address_claimed_by_other_history(db: Session, address: str, user_id: int) -> bool:
    clean = (address or "").strip().lower()
    if not clean:
        return False
    row = (
        db.query(MailboxHistory.id, MailboxHistory.user_id)
        .filter(func.lower(MailboxHistory.address) == clean)
        .order_by(MailboxHistory.id.desc())
        .first()
    )
    if not row:
        return False
    return row[1] != user_id


def _is_address_taken(db: Session, address: str, user_id: int) -> bool:
    clean = address.strip().lower()
    if db.query(Mailbox.id).filter(func.lower(Mailbox.address) == clean).first():
        return True
    if is_address_claimed_by_other_history(db, clean, user_id):
        return True
    return False


def resolve_temp_prefix(
    db: Session,
    *,
    user: User,
    domain_name: str,
    grant: Optional[Dict[str, Any]],
    requested_prefix: Optional[str],
    is_admin: bool,
    validate_prefix_fn: Callable[[str], str],
) -> str:
    """Resolve and validate a temporary mailbox prefix according to the grant's `prefix_mode`."""
    req = (requested_prefix or "").strip().lower()
    dom_low = domain_name.strip().lower()

    if is_admin:
        if req:
            pfx = validate_prefix_fn(req)
            if db.query(Mailbox.id).filter(func.lower(Mailbox.address) == f"{pfx}@{dom_low}").first():
                raise TempMailboxConflictError(f"ADDRESS_EXISTS: 邮箱 {pfx}@{dom_low} 已存在")
            return pfx
        for _ in range(30):
            cand = f"t-{_rand_token(10)}"
            if not db.query(Mailbox.id).filter(func.lower(Mailbox.address) == f"{cand}@{dom_low}").first():
                return cand
        raise RuntimeError("无法生成唯一的随机邮箱前缀")

    mode = (grant or {}).get("prefix_mode") or "random_only"
    if mode not in VALID_PREFIX_MODES:
        mode = "random_only"

    if mode == "random_only":
        if req:
            raise TempMailboxPolicyError(
                "PREFIX_MODE_RANDOM_ONLY: 当前域名仅允许系统自动生成随机临时前缀，请省略 prefix 并将用途填写在 name（备注）中"
            )
        for _ in range(30):
            cand = f"t-{_rand_token(10)}"
            if not _is_address_taken(db, f"{cand}@{dom_low}", user.id):
                return cand
        raise RuntimeError("无法生成唯一的随机邮箱前缀")

    # namespaced_custom
    ns = normalize_namespace((grant or {}).get("namespace"), user.username or "u")
    if not req:
        for _ in range(30):
            cand = f"{ns}-{_rand_token(8)}"
            if not _is_address_taken(db, f"{cand}@{dom_low}", user.id):
                return cand
        raise RuntimeError("无法生成唯一的随机邮箱前缀")

    tag = re.sub(r"[^a-z0-9_-]+", "-", req).strip("-_")
    tag = re.sub(r"-{2,}", "-", tag)
    if len(tag) < 2:
        raise TempMailboxPolicyError("INVALID_PREFIX_TAG: 自定义标签至少需要 2 位字母或数字")
    if tag in RESERVED_PREFIXES:
        raise TempMailboxPolicyError(f"RESERVED_PREFIX: '{tag}' 为系统保留词，请换一个自定义标签")
    tag = tag[:20].rstrip("-_")
    if not tag:
        raise TempMailboxPolicyError("INVALID_PREFIX_TAG: 自定义标签格式无效")

    for _ in range(30):
        cand = f"{ns}-{tag}-{_rand_token(4)}"
        if len(cand) > 48:
            cand = f"{ns[:14]}-{tag[:18]}-{_rand_token(4)}"
        cand = validate_prefix_fn(cand)
        if not _is_address_taken(db, f"{cand}@{dom_low}", user.id):
            return cand
    raise TempMailboxConflictError("ADDRESS_EXISTS: 无法为该标签分配唯一地址，请换一个标签")


def record_mailbox_history(db: Session, mb: Mailbox, *, end_reason: str = "expired") -> Optional[MailboxHistory]:
    """Persist lightweight metadata of an ended local mailbox (skips external IMAP mailboxes)."""
    if not mb or getattr(mb, "is_external", False):
        return None
    owner_name = ""
    if mb.owner_id:
        owner = mb.owner or db.query(User).filter(User.id == mb.owner_id).first()
        if owner and owner.username:
            owner_name = owner.username
    dom_name = ""
    if mb.domain:
        dom_name = mb.domain.name
    elif mb.address and "@" in mb.address:
        dom_name = mb.address.split("@", 1)[1]

    rec = MailboxHistory(
        user_id=mb.owner_id,
        username_snapshot=owner_name,
        domain_id=mb.domain_id,
        domain_name=dom_name,
        prefix=mb.prefix,
        address=mb.address,
        name=(mb.name or "")[:100],
        is_temp=bool(getattr(mb, "is_temp", False)),
        created_at=mb.created_at,
        expires_at=getattr(mb, "expires_at", None),
        ended_at=datetime.now(timezone.utc).replace(tzinfo=None),
        end_reason=end_reason,
    )
    db.add(rec)
    return rec


def create_temp_mailbox_for_user(
    db: Session,
    *,
    user: User,
    domain_id: Optional[int] = None,
    domain_name: Optional[str] = None,
    requested_prefix: Optional[str] = None,
    name: Optional[str] = None,
    ttl_hours: Optional[int] = None,
    allowed_addresses: Optional[List[str]] = None,
    provision_fn: Callable[..., Any],
    deprovision_fn: Callable[..., Any],
    validate_prefix_fn: Callable[[str], str],
    validate_domain_fn: Callable[[str], str],
    provision_error_cls: type,
) -> Mailbox:
    """Create and provision a TTL-bounded temporary mailbox for `user`."""
    adm = is_user_admin(user)
    cap = get_admin_cap(user=user)
    if not adm and not cap.get("allow_temp_provision", True):
        raise TempMailboxPolicyError("POLICY_PROVISION_DISABLED: 管理员未开启您的临时邮箱创建权限")

    grants = get_user_temp_grants(db, user)
    target_grant: Optional[Dict[str, Any]] = None
    dom_obj: Optional[Domain] = None

    if domain_id is not None:
        dom_obj = db.query(Domain).filter(Domain.id == int(domain_id)).first()
        if not dom_obj or getattr(dom_obj, "is_external", False):
            raise TempMailboxNotFoundError("DOMAIN_NOT_FOUND: 目标本地域名不存在")
        target_grant = next((g for g in grants if g["domain_id"] == dom_obj.id), None)
    elif domain_name and domain_name.strip():
        clean_dom = validate_domain_fn(domain_name.strip().lower())
        dom_obj = db.query(Domain).filter(func.lower(Domain.name) == clean_dom).first()
        if not dom_obj or getattr(dom_obj, "is_external", False):
            raise TempMailboxNotFoundError("DOMAIN_NOT_FOUND: 目标本地域名不存在")
        target_grant = next((g for g in grants if g["domain_id"] == dom_obj.id), None)
    else:
        if grants:
            target_grant = grants[0]
            dom_obj = db.query(Domain).filter(Domain.id == target_grant["domain_id"]).first()
        elif adm:
            dom_obj = db.query(Domain).filter(Domain.is_external == False).order_by(Domain.id.asc()).first()

    if not dom_obj:
        if not adm:
            raise TempMailboxPolicyError("NO_GRANTED_TEMP_DOMAIN: 管理员尚未为您授权可创建临时邮箱的域名")
        raise TempMailboxNotFoundError("DOMAIN_NOT_FOUND: 尚未配置本地域名")

    if not adm and target_grant is None:
        raise TempMailboxPolicyError(f"DOMAIN_FORBIDDEN: 您未被授权在 @{dom_obj.name} 下创建临时邮箱")

    if not adm:
        active_temp = (
            db.query(Mailbox.id)
            .filter(Mailbox.owner_id == user.id, Mailbox.is_temp == True, Mailbox.is_external == False)
            .count()
        )
        quota = int(cap.get("temp_quota", 20))
        if active_temp >= quota:
            raise TempMailboxPolicyError(f"TEMP_QUOTA_EXCEEDED: 活跃临时邮箱已达上限（{active_temp}/{quota}），请先删除不用的临时邮箱")

    pfx = resolve_temp_prefix(
        db,
        user=user,
        domain_name=dom_obj.name,
        grant=target_grant,
        requested_prefix=requested_prefix,
        is_admin=adm,
        validate_prefix_fn=validate_prefix_fn,
    )
    full_address = f"{pfx}@{dom_obj.name}"

    if allowed_addresses:
        if full_address.lower() not in {a.strip().lower() for a in allowed_addresses}:
            raise TempMailboxPolicyError(f"MAILBOX_FORBIDDEN: API Key 白名单未包含 '{full_address}'")

    if not adm:
        _check_temp_rate(user.id, int(cap.get("temp_rate_per_hour", 10)))

    max_ttl = int(cap.get("max_temp_ttl_hours", 720))
    def_ttl = int(cap.get("default_temp_ttl_hours", 168))
    if ttl_hours is None:
        eff_ttl = def_ttl
    else:
        eff_ttl = max(1, min(int(ttl_hours), max_ttl))

    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    expires_at = now_utc + timedelta(hours=eff_ttl)
    clean_name = (name or "").strip()[:100] or pfx

    mb = Mailbox(
        domain_id=dom_obj.id,
        owner_id=user.id,
        prefix=pfx,
        address=full_address,
        name=clean_name,
        role="disposable",
        is_default=False,
        is_vip=False,
        is_temp=True,
        expires_at=expires_at,
    )
    db.add(mb)
    db.flush()

    lbl_temp = (
        db.query(MailboxLabel)
        .filter(MailboxLabel.user_id == user.id, MailboxLabel.name.in_(["临时邮箱", "自动化"]))
        .order_by(MailboxLabel.id.asc())
        .first()
    )
    if lbl_temp:
        db.add(MailboxLabelMapping(mailbox_id=mb.id, label_id=lbl_temp.id))
        db.flush()

    try:
        provision_fn(dom_obj.name, pfx, strict=True)
    except provision_error_cls as exc:
        db.rollback()
        try:
            deprovision_fn(dom_obj.name, pfx, strict=False)
        except Exception:
            pass
        raise RuntimeError(f"系统邮箱底层开通失败: {exc}") from exc

    db.commit()
    db.refresh(mb)
    if not adm:
        _record_temp_rate(user.id)
    return mb


def sweep_expired_temp_mailboxes(
    db: Session,
    *,
    deprovision_fn: Callable[..., Any],
    cleanup_cache_fn: Callable[..., Any],
) -> int:
    """Deprovision and archive all expired temporary mailboxes into `mailbox_history`."""
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    expired = (
        db.query(Mailbox)
        .filter(
            Mailbox.is_temp == True,
            Mailbox.is_external == False,
            Mailbox.expires_at.isnot(None),
            Mailbox.expires_at <= now_utc,
        )
        .all()
    )
    cleaned = 0
    for mb in expired:
        dom_name = mb.domain.name if mb.domain else (mb.address.split("@", 1)[1] if "@" in mb.address else "")
        try:
            deprovision_fn(dom_name, mb.prefix, strict=True)
        except Exception as exc:
            print(f"Temp mailbox expiry deprovision skipped for {mb.address}: {exc}")
            db.rollback()
            continue
        try:
            record_mailbox_history(db, mb, end_reason="expired")
            mails = db.query(Mail).filter(Mail.mailbox_id == mb.id).all()
            cleanup_cache_fn(mails, mailbox_ids=[mb.id])
            db.query(MailboxLabelMapping).filter(MailboxLabelMapping.mailbox_id == mb.id).delete()
            db.delete(mb)
            db.commit()
            cleaned += 1
        except Exception as exc:
            print(f"Temp mailbox expiry DB cleanup failed for {mb.address}: {exc}")
            db.rollback()
    return cleaned


def _reassign_mailbox_owner(db: Session, mb: Mailbox, new_owner: User) -> None:
    """Transfer a local mailbox to `new_owner` and reset label/group mappings."""
    db.query(MailboxLabelMapping).filter(MailboxLabelMapping.mailbox_id == mb.id).delete()
    mb.group_id = None
    mb.owner_id = new_owner.id
    mb.is_default = False
    target_lbl = (
        db.query(MailboxLabel)
        .filter(MailboxLabel.user_id == new_owner.id, MailboxLabel.name.in_(["常用邮箱", "临时邮箱"]))
        .order_by(MailboxLabel.id.asc())
        .first()
    )
    if target_lbl:
        db.add(MailboxLabelMapping(mailbox_id=mb.id, label_id=target_lbl.id))


def _serialize_history(rec: MailboxHistory, fmt_iso: Callable[[Any], str]) -> Dict[str, Any]:
    return {
        "id": rec.id,
        "user_id": rec.user_id,
        "username_snapshot": rec.username_snapshot or "",
        "domain_id": rec.domain_id,
        "domain_name": rec.domain_name,
        "prefix": rec.prefix,
        "address": rec.address,
        "name": rec.name or "",
        "is_temp": bool(rec.is_temp),
        "created_at": fmt_iso(rec.created_at) if rec.created_at else None,
        "expires_at": fmt_iso(rec.expires_at) if rec.expires_at else None,
        "ended_at": fmt_iso(rec.ended_at) if rec.ended_at else None,
        "end_reason": rec.end_reason or "expired",
        "restored_at": fmt_iso(rec.restored_at) if rec.restored_at else None,
        "restored_mailbox_id": rec.restored_mailbox_id,
    }


def _apply_user_grants(db: Session, user: User, grants_payload: Optional[List["DomainGrantInput"]]) -> None:
    if grants_payload is None:
        return
    db.query(UserDomainGrant).filter(UserDomainGrant.user_id == user.id).delete()
    seen: set[int] = set()
    for g in grants_payload:
        did = int(g.domain_id)
        if did in seen or not g.allow_temp:
            continue
        dom = db.query(Domain).filter(Domain.id == did, Domain.is_external == False).first()
        if not dom:
            continue
        seen.add(did)
        mode = g.prefix_mode if g.prefix_mode in VALID_PREFIX_MODES else "random_only"
        ns = normalize_namespace(g.namespace, user.username or "u") if (g.namespace and g.namespace.strip()) else ""
        db.add(UserDomainGrant(
            user_id=user.id,
            domain_id=did,
            allow_temp=True,
            prefix_mode=mode,
            namespace=ns,
        ))


def _serialize_admin_user(db: Session, u: User, fmt_iso: Callable[[Any], str]) -> Dict[str, Any]:
    adm = is_user_admin(u)
    mbs = db.query(Mailbox.is_temp, Mailbox.is_external).filter(owned_mailbox_filter(u)).all()
    perm_c = sum(1 for is_t, is_e in mbs if not is_t and not is_e)
    temp_c = sum(1 for is_t, is_e in mbs if is_t and not is_e)
    ext_c = sum(1 for _, is_e in mbs if is_e)
    return {
        "id": u.id,
        "username": u.username,
        "display_name": u.display_name or u.username,
        "email": u.email or "",
        "role": u.role or "member",
        "is_admin": adm,
        "is_active": is_user_active(u),
        "admin_cap": get_admin_cap(user=u),
        "temp_grants": get_user_temp_grants(db, u) if not adm else [],
        "mailbox_counts": {"permanent": perm_c, "temp": temp_c, "external": ext_c, "total": len(mbs)},
        "created_at": fmt_iso(u.created_at) if u.created_at else None,
    }


class TempMailboxCreatePayload(BaseModel):
    domain_id: Optional[int] = None
    domain: Optional[str] = None
    prefix: Optional[str] = None
    name: Optional[str] = Field(None, max_length=100)
    ttl_hours: Optional[int] = Field(None, ge=1, le=8760)


class TempMailboxRenewPayload(BaseModel):
    ttl_hours: Optional[int] = Field(None, ge=1, le=8760)


class DomainGrantInput(BaseModel):
    domain_id: int
    allow_temp: bool = True
    prefix_mode: str = "random_only"
    namespace: Optional[str] = ""


class AdminUserCreatePayload(BaseModel):
    username: str = Field(..., min_length=2, max_length=49)
    display_name: Optional[str] = Field(None, max_length=100)
    email: Optional[str] = Field(None, max_length=100)
    password: Optional[str] = Field(None, max_length=200)
    role: str = Field("member")
    admin_cap: Optional[Dict[str, Any]] = None
    temp_grants: Optional[List[DomainGrantInput]] = None


class AdminUserUpdatePayload(BaseModel):
    display_name: Optional[str] = Field(None, max_length=100)
    email: Optional[str] = Field(None, max_length=100)
    role: Optional[str] = None
    is_active: Optional[bool] = None
    admin_cap: Optional[Dict[str, Any]] = None
    temp_grants: Optional[List[DomainGrantInput]] = None


class AdminResetPasswordPayload(BaseModel):
    new_password: Optional[str] = Field(None, max_length=200)


class AdminMailboxCreatePayload(BaseModel):
    domain_id: int
    prefix: str
    owner_id: int
    name: Optional[str] = ""
    role: Optional[str] = "personal"
    is_temp: bool = False
    ttl_hours: Optional[int] = Field(None, ge=1, le=8760)


class AdminMailboxAssignPayload(BaseModel):
    owner_id: int


class AdminHistoryRestorePayload(BaseModel):
    owner_id: Optional[int] = None
    as_temp: bool = False
    ttl_hours: Optional[int] = Field(None, ge=1, le=8760)
    name: Optional[str] = None


def _map_temp_error(exc: Exception) -> HTTPException:
    if isinstance(exc, TempMailboxRateLimitError):
        return HTTPException(status_code=429, detail=str(exc))
    if isinstance(exc, TempMailboxPolicyError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, TempMailboxConflictError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, TempMailboxNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    return HTTPException(status_code=500, detail=str(exc))


def register_multi_user_routes(
    app: FastAPI,
    *,
    get_db_dep: Callable,
    provision_fn: Callable[..., Any],
    deprovision_fn: Callable[..., Any],
    cleanup_cache_fn: Callable[..., Any],
    validate_prefix_fn: Callable[[str], str],
    validate_domain_fn: Callable[[str], str],
    format_utc_iso_fn: Callable[[Any], str],
    escape_like_fn: Callable[[str], str],
    provision_error_cls: type,
) -> None:
    """Register temporary mailbox user routes and admin-only management routes."""

    @app.post("/api/temp-mailboxes", tags=["Temp Mailboxes"])
    def api_create_temp_mailbox(
        payload: TempMailboxCreatePayload,
        request: Request,
        db: Session = Depends(get_db_dep),
    ):
        user = require_current_user(request, db)
        if getattr(request.state, "auth_type", "") == "api_key":
            raise HTTPException(status_code=403, detail="请使用 MCP create_mailbox 或 /api/agent/mailboxes")
        try:
            mb = create_temp_mailbox_for_user(
                db,
                user=user,
                domain_id=payload.domain_id,
                domain_name=payload.domain,
                requested_prefix=payload.prefix,
                name=payload.name,
                ttl_hours=payload.ttl_hours,
                provision_fn=provision_fn,
                deprovision_fn=deprovision_fn,
                validate_prefix_fn=validate_prefix_fn,
                validate_domain_fn=validate_domain_fn,
                provision_error_cls=provision_error_cls,
            )
        except HTTPException:
            raise
        except Exception as exc:
            raise _map_temp_error(exc) from exc

        return {
            "status": "created",
            "id": mb.id,
            "address": mb.address,
            "prefix": mb.prefix,
            "domain_id": mb.domain_id,
            "domain": mb.domain.name if mb.domain else "",
            "name": mb.name,
            "role": mb.role,
            "is_temp": True,
            "expires_at": format_utc_iso_fn(mb.expires_at) if mb.expires_at else None,
        }

    @app.post("/api/mailboxes/{mailbox_id}/renew", tags=["Temp Mailboxes"])
    def api_renew_temp_mailbox(
        mailbox_id: int,
        request: Request,
        payload: Optional[TempMailboxRenewPayload] = None,
        db: Session = Depends(get_db_dep),
    ):
        user = require_current_user(request, db)
        mb = db.query(Mailbox).filter(Mailbox.id == mailbox_id, owned_mailbox_filter(user)).first()
        if not mb:
            raise HTTPException(status_code=404, detail="Mailbox not found")
        if not mb.is_temp or mb.is_external:
            raise HTTPException(status_code=400, detail="仅临时域名邮箱支持续期")

        cap = get_admin_cap(user=user)
        max_ttl = int(cap.get("max_temp_ttl_hours", 720))
        def_ttl = int(cap.get("default_temp_ttl_hours", 168))
        req_ttl = payload.ttl_hours if (payload and payload.ttl_hours is not None) else def_ttl
        eff_ttl = max(1, min(int(req_ttl), max_ttl))

        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        mb.expires_at = now_utc + timedelta(hours=eff_ttl)
        db.commit()
        db.refresh(mb)
        return {
            "status": "renewed",
            "id": mb.id,
            "address": mb.address,
            "expires_at": format_utc_iso_fn(mb.expires_at),
        }

    @app.get("/api/mailbox-history", tags=["Temp Mailboxes"])
    def api_list_my_mailbox_history(
        request: Request,
        q: Optional[str] = Query(None),
        limit: int = Query(100, ge=1, le=500),
        db: Session = Depends(get_db_dep),
    ):
        user = require_current_user(request, db)
        qry = db.query(MailboxHistory).filter(MailboxHistory.user_id == user.id)
        if q and q.strip():
            pat = f"%{escape_like_fn(q.strip())}%"
            qry = qry.filter(or_(
                MailboxHistory.address.ilike(pat, escape="\\"),
                MailboxHistory.name.ilike(pat, escape="\\"),
            ))
        total = qry.count()
        rows = qry.order_by(MailboxHistory.ended_at.desc(), MailboxHistory.id.desc()).limit(limit).all()
        return {"total": total, "items": [_serialize_history(r, format_utc_iso_fn) for r in rows]}

    # ----------------- ADMIN ROUTES (session + admin only) -----------------

    @app.get("/api/admin/overview", tags=["Admin"])
    def api_admin_overview(request: Request, db: Session = Depends(get_db_dep)):
        require_admin_user(request, db, session_only=True)
        local_doms = db.query(Domain).filter(Domain.is_external == False).order_by(Domain.id.asc()).all()
        return {
            "stats": {
                "users": db.query(User.id).count(),
                "local_domains": len(local_doms),
                "active_temp_mailboxes": db.query(Mailbox.id).filter(Mailbox.is_temp == True, Mailbox.is_external == False).count(),
                "history_records": db.query(MailboxHistory.id).count(),
            },
            "local_domains": [
                {"id": d.id, "name": d.name, "description": d.description or ""}
                for d in local_doms
            ],
        }

    @app.get("/api/admin/users", tags=["Admin"])
    def api_admin_list_users(request: Request, db: Session = Depends(get_db_dep)):
        require_admin_user(request, db, session_only=True)
        users = db.query(User).order_by(User.id.asc()).all()
        return {"total": len(users), "items": [_serialize_admin_user(db, u, format_utc_iso_fn) for u in users]}

    @app.post("/api/admin/users", tags=["Admin"])
    def api_admin_create_user(
        payload: AdminUserCreatePayload,
        request: Request,
        db: Session = Depends(get_db_dep),
    ):
        require_admin_user(request, db, session_only=True)
        uname = payload.username.strip()
        if not USERNAME_RE.match(uname):
            raise HTTPException(status_code=400, detail="用户名格式无效（需 2–49 位字母、数字或 ._-）")
        if db.query(User.id).filter(func.lower(User.username) == uname.lower()).first():
            raise HTTPException(status_code=409, detail="该用户名已存在")

        role = (payload.role or "member").strip().lower()
        if role not in ("member", "admin"):
            raise HTTPException(status_code=400, detail="无效的角色，仅支持 member 或 admin")

        if payload.password and payload.password.strip():
            raw_pw = payload.password.strip()
            if len(raw_pw) < 10:
                raise HTTPException(status_code=400, detail="密码长度至少 10 位")
        else:
            raw_pw = f"Pm#{secrets.token_urlsafe(10)}"

        adm_cap = normalize_admin_cap(payload.admin_cap, is_admin=(role == "admin"))
        init_pol = dict(DEFAULT_AGENT_POLICY)
        if role == "member" and adm_cap.get("allow_temp_provision", True):
            init_pol["allow_provision"] = True
        init_pol = normalize_agent_policy(init_pol)

        api_key = generate_api_key()
        new_user = User(
            username=uname,
            display_name=(payload.display_name or "").strip() or uname,
            email=(payload.email or "").strip() or "",
            role=role,
            is_active=True,
            password_hash=hash_password(raw_pw),
            session_secret=secrets.token_hex(32),
            api_key=api_key,
            api_key_hash=hash_api_key(api_key),
        )
        new_user.settings = {
            "admin_cap": adm_cap,
            "agent_policy": init_pol,
            "default_labels_initialized": True,
        }
        db.add(new_user)
        db.flush()

        seed_default_user_labels(db, new_user)
        _apply_user_grants(db, new_user, payload.temp_grants)
        db.commit()
        db.refresh(new_user)
        return {
            "status": "created",
            "initial_password": raw_pw,
            "user": _serialize_admin_user(db, new_user, format_utc_iso_fn),
        }

    @app.patch("/api/admin/users/{user_id}", tags=["Admin"])
    def api_admin_update_user(
        user_id: int,
        payload: AdminUserUpdatePayload,
        request: Request,
        db: Session = Depends(get_db_dep),
    ):
        actor = require_admin_user(request, db, session_only=True)
        target = db.query(User).filter(User.id == user_id).first()
        if not target:
            raise HTTPException(status_code=404, detail="用户不存在")

        if payload.is_active is not None:
            next_active = bool(payload.is_active)
            if not next_active and target.id == actor.id:
                raise HTTPException(status_code=400, detail="不能禁用当前登录的管理员账号")
            if not next_active and is_user_admin(target):
                other_admins = (
                    db.query(User.id)
                    .filter(User.id != target.id, func.lower(User.role) == "admin", or_(User.is_active == True, User.is_active.is_(None)))
                    .count()
                )
                if other_admins == 0:
                    raise HTTPException(status_code=400, detail="至少保留一个活跃管理员账号")
            target.is_active = next_active
            if not next_active:
                target.session_secret = secrets.token_hex(32)

        if payload.role is not None:
            new_role = payload.role.strip().lower()
            if new_role not in ("member", "admin"):
                raise HTTPException(status_code=400, detail="无效的角色")
            if new_role != "admin" and is_user_admin(target):
                if target.id == actor.id:
                    raise HTTPException(status_code=400, detail="不能降级当前登录的管理员账号")
                other_admins = (
                    db.query(User.id)
                    .filter(User.id != target.id, func.lower(User.role) == "admin", or_(User.is_active == True, User.is_active.is_(None)))
                    .count()
                )
                if other_admins == 0:
                    raise HTTPException(status_code=400, detail="至少保留一个活跃管理员账号")
            target.role = new_role

        if payload.display_name is not None:
            target.display_name = payload.display_name.strip() or target.username
        if payload.email is not None:
            target.email = payload.email.strip()

        if payload.admin_cap is not None:
            cfg = dict(target.settings or {})
            base_cap = normalize_admin_cap(cfg.get("admin_cap"), is_admin=is_user_admin(target))
            merged = {**base_cap, **payload.admin_cap}
            cfg["admin_cap"] = normalize_admin_cap(merged, is_admin=is_user_admin(target))
            target.settings = cfg

        _apply_user_grants(db, target, payload.temp_grants)
        db.commit()
        db.refresh(target)
        return {"status": "updated", "user": _serialize_admin_user(db, target, format_utc_iso_fn)}

    @app.post("/api/admin/users/{user_id}/reset-password", tags=["Admin"])
    def api_admin_reset_password(
        user_id: int,
        request: Request,
        payload: Optional[AdminResetPasswordPayload] = None,
        db: Session = Depends(get_db_dep),
    ):
        require_admin_user(request, db, session_only=True)
        target = db.query(User).filter(User.id == user_id).first()
        if not target:
            raise HTTPException(status_code=404, detail="用户不存在")
        if payload and payload.new_password and payload.new_password.strip():
            new_pw = payload.new_password.strip()
            if len(new_pw) < 10:
                raise HTTPException(status_code=400, detail="密码长度至少 10 位")
        else:
            new_pw = f"Pm#{secrets.token_urlsafe(10)}"
        target.password_hash = hash_password(new_pw)
        target.session_secret = secrets.token_hex(32)
        db.commit()
        return {"status": "reset", "user_id": target.id, "username": target.username, "new_password": new_pw}

    @app.delete("/api/admin/users/{user_id}", tags=["Admin"])
    def api_admin_delete_user(
        user_id: int,
        request: Request,
        reassign_to_admin: bool = Query(True),
        db: Session = Depends(get_db_dep),
    ):
        actor = require_admin_user(request, db, session_only=True)
        target = db.query(User).filter(User.id == user_id).first()
        if not target:
            raise HTTPException(status_code=404, detail="用户不存在")
        if target.id == actor.id:
            raise HTTPException(status_code=400, detail="不能删除当前登录的管理员账号")
        if is_user_admin(target):
            other_admins = (
                db.query(User.id)
                .filter(User.id != target.id, func.lower(User.role) == "admin", or_(User.is_active == True, User.is_active.is_(None)))
                .count()
            )
            if other_admins == 0:
                raise HTTPException(status_code=400, detail="至少保留一个活跃管理员账号")

        # Always delete the target user's external mailboxes (never transfer third-party IMAP credentials)
        owned_mbs = db.query(Mailbox).filter(Mailbox.owner_id == target.id).all()
        for mb in owned_mbs:
            if mb.is_external or (not reassign_to_admin) or mb.is_temp:
                dom = mb.domain
                if not mb.is_external:
                    try:
                        deprovision_fn(dom.name if dom else "", mb.prefix, strict=False)
                    except Exception:
                        pass
                    record_mailbox_history(db, mb, end_reason="admin_deleted")
                mails = db.query(Mail).filter(Mail.mailbox_id == mb.id).all()
                cleanup_cache_fn(mails, mailbox_ids=[mb.id])
                db.query(MailboxLabelMapping).filter(MailboxLabelMapping.mailbox_id == mb.id).delete()
                db.delete(mb)
            else:
                _reassign_mailbox_owner(db, mb, actor)

        # Preserve history rows with username snapshot (unlink user_id)
        db.query(MailboxHistory).filter(MailboxHistory.user_id == target.id).update(
            {MailboxHistory.user_id: None}, synchronize_session=False
        )
        # Reassign any Domain owned by deleted user to primary admin
        db.query(Domain).filter(Domain.user_id == target.id).update(
            {Domain.user_id: actor.id}, synchronize_session=False
        )
        db.query(MailboxLabelMapping).filter(
            MailboxLabelMapping.label_id.in_(db.query(MailboxLabel.id).filter(MailboxLabel.user_id == target.id))
        ).delete(synchronize_session=False)
        db.delete(target)
        db.commit()
        return {"status": "deleted", "user_id": user_id}

    @app.get("/api/admin/mailboxes", tags=["Admin"])
    def api_admin_list_mailboxes(
        request: Request,
        owner_id: Optional[int] = Query(None),
        domain_id: Optional[int] = Query(None),
        is_temp: Optional[bool] = Query(None),
        db: Session = Depends(get_db_dep),
    ):
        require_admin_user(request, db, session_only=True)
        q = db.query(Mailbox)
        if owner_id is not None:
            q = q.filter(Mailbox.owner_id == owner_id)
        if domain_id is not None:
            q = q.filter(Mailbox.domain_id == domain_id)
        if is_temp is not None:
            q = q.filter(Mailbox.is_temp == bool(is_temp))
        rows = q.order_by(Mailbox.is_external.asc(), Mailbox.is_temp.desc(), Mailbox.id.asc()).all()
        primary = get_primary_admin(db)
        users_by_id = {u.id: u.username for u in db.query(User.id, User.username).all()}
        items = []
        for mb in rows:
            eff_oid = mb.owner_id if mb.owner_id is not None else (primary.id if primary else None)
            items.append({
                "id": mb.id,
                "address": mb.address,
                "prefix": mb.prefix,
                "domain_id": mb.domain_id,
                "domain_name": mb.domain.name if mb.domain else "",
                "owner_id": eff_oid,
                "owner_username": users_by_id.get(eff_oid, ""),
                "name": mb.name,
                "role": mb.role,
                "is_temp": bool(mb.is_temp),
                "is_external": bool(mb.is_external),
                "expires_at": format_utc_iso_fn(mb.expires_at) if mb.expires_at else None,
                "created_at": format_utc_iso_fn(mb.created_at) if mb.created_at else None,
            })
        return {"total": len(items), "items": items}

    @app.post("/api/admin/mailboxes", tags=["Admin"])
    def api_admin_create_mailbox(
        payload: AdminMailboxCreatePayload,
        request: Request,
        db: Session = Depends(get_db_dep),
    ):
        require_admin_user(request, db, session_only=True)
        dom = db.query(Domain).filter(Domain.id == payload.domain_id, Domain.is_external == False).first()
        if not dom:
            raise HTTPException(status_code=404, detail="目标本地域名不存在")
        owner = db.query(User).filter(User.id == payload.owner_id).first()
        if not owner:
            raise HTTPException(status_code=404, detail="目标成员不存在")

        pfx = validate_prefix_fn(payload.prefix)
        full_address = f"{pfx}@{dom.name}"
        if db.query(Mailbox.id).filter(func.lower(Mailbox.address) == full_address.lower()).first():
            raise HTTPException(status_code=409, detail="该邮箱地址已存在")

        expires_at = None
        if payload.is_temp:
            ttl = payload.ttl_hours or 168
            expires_at = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=ttl)

        mb = Mailbox(
            domain_id=dom.id,
            owner_id=owner.id,
            prefix=pfx,
            address=full_address,
            name=(payload.name or "").strip() or pfx,
            role="disposable" if payload.is_temp else (payload.role or "personal"),
            is_default=False,
            is_temp=bool(payload.is_temp),
            expires_at=expires_at,
        )
        db.add(mb)
        db.flush()

        lbl_name_pref = ["临时邮箱", "常用邮箱"] if payload.is_temp else ["常用邮箱"]
        lbl = (
            db.query(MailboxLabel)
            .filter(MailboxLabel.user_id == owner.id, MailboxLabel.name.in_(lbl_name_pref))
            .order_by(MailboxLabel.id.asc())
            .first()
        )
        if lbl:
            db.add(MailboxLabelMapping(mailbox_id=mb.id, label_id=lbl.id))

        try:
            provision_fn(dom.name, pfx, strict=True)
        except provision_error_cls as exc:
            db.rollback()
            deprovision_fn(dom.name, pfx, strict=False)
            raise HTTPException(status_code=500, detail=f"系统邮箱底层开通失败: {exc}")

        db.commit()
        db.refresh(mb)
        return {
            "status": "created",
            "id": mb.id,
            "address": mb.address,
            "owner_id": mb.owner_id,
            "owner_username": owner.username,
            "is_temp": bool(mb.is_temp),
            "expires_at": format_utc_iso_fn(mb.expires_at) if mb.expires_at else None,
        }

    @app.post("/api/admin/mailboxes/{mailbox_id}/assign", tags=["Admin"])
    def api_admin_assign_mailbox(
        mailbox_id: int,
        payload: AdminMailboxAssignPayload,
        request: Request,
        db: Session = Depends(get_db_dep),
    ):
        require_admin_user(request, db, session_only=True)
        mb = db.query(Mailbox).filter(Mailbox.id == mailbox_id).first()
        if not mb:
            raise HTTPException(status_code=404, detail="Mailbox not found")
        if mb.is_external:
            raise HTTPException(status_code=400, detail="外部第三方邮箱不支持跨成员转移归属")
        new_owner = db.query(User).filter(User.id == payload.owner_id).first()
        if not new_owner:
            raise HTTPException(status_code=404, detail="目标成员不存在")
        _reassign_mailbox_owner(db, mb, new_owner)
        db.commit()
        return {"status": "assigned", "id": mb.id, "owner_id": new_owner.id, "owner_username": new_owner.username}

    @app.post("/api/admin/mailboxes/{mailbox_id}/promote", tags=["Admin"])
    def api_admin_promote_mailbox(
        mailbox_id: int,
        request: Request,
        db: Session = Depends(get_db_dep),
    ):
        require_admin_user(request, db, session_only=True)
        mb = db.query(Mailbox).filter(Mailbox.id == mailbox_id).first()
        if not mb:
            raise HTTPException(status_code=404, detail="Mailbox not found")
        if mb.is_external:
            raise HTTPException(status_code=400, detail="外部邮箱无需转正")
        mb.is_temp = False
        mb.expires_at = None
        if mb.role == "disposable":
            mb.role = "personal"
        db.commit()
        return {"status": "promoted", "id": mb.id, "address": mb.address, "is_temp": False}

    @app.get("/api/admin/mailbox-history", tags=["Admin"])
    def api_admin_list_mailbox_history(
        request: Request,
        user_id: Optional[int] = Query(None),
        q: Optional[str] = Query(None),
        limit: int = Query(200, ge=1, le=1000),
        db: Session = Depends(get_db_dep),
    ):
        require_admin_user(request, db, session_only=True)
        qry = db.query(MailboxHistory)
        if user_id is not None:
            qry = qry.filter(MailboxHistory.user_id == user_id)
        if q and q.strip():
            pat = f"%{escape_like_fn(q.strip())}%"
            qry = qry.filter(or_(
                MailboxHistory.address.ilike(pat, escape="\\"),
                MailboxHistory.name.ilike(pat, escape="\\"),
                MailboxHistory.username_snapshot.ilike(pat, escape="\\"),
            ))
        total = qry.count()
        rows = qry.order_by(MailboxHistory.ended_at.desc(), MailboxHistory.id.desc()).limit(limit).all()
        return {"total": total, "items": [_serialize_history(r, format_utc_iso_fn) for r in rows]}

    @app.post("/api/admin/mailbox-history/{history_id}/restore", tags=["Admin"])
    def api_admin_restore_mailbox_history(
        history_id: int,
        request: Request,
        payload: Optional[AdminHistoryRestorePayload] = None,
        db: Session = Depends(get_db_dep),
    ):
        actor = require_admin_user(request, db, session_only=True)
        rec = db.query(MailboxHistory).filter(MailboxHistory.id == history_id).first()
        if not rec:
            raise HTTPException(status_code=404, detail="历史记录不存在")

        full_address = rec.address.strip().lower()
        if db.query(Mailbox.id).filter(func.lower(Mailbox.address) == full_address).first():
            raise HTTPException(status_code=409, detail="该邮箱地址当前已存在且处于活跃状态")

        dom = None
        if rec.domain_id:
            dom = db.query(Domain).filter(Domain.id == rec.domain_id, Domain.is_external == False).first()
        if not dom and rec.domain_name:
            dom = db.query(Domain).filter(func.lower(Domain.name) == rec.domain_name.lower(), Domain.is_external == False).first()
        if not dom:
            raise HTTPException(status_code=404, detail="原所属本地域名已不存在")

        target_oid = (payload.owner_id if payload and payload.owner_id is not None else rec.user_id) or actor.id
        owner = db.query(User).filter(User.id == target_oid).first() or actor

        as_temp = bool(payload.as_temp) if payload else False
        expires_at = None
        if as_temp:
            ttl = (payload.ttl_hours if payload and payload.ttl_hours else 168)
            expires_at = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=ttl)

        clean_name = ((payload.name if payload and payload.name else rec.name) or rec.prefix).strip()[:100]
        mb = Mailbox(
            domain_id=dom.id,
            owner_id=owner.id,
            prefix=rec.prefix,
            address=full_address,
            name=clean_name,
            role="disposable" if as_temp else "personal",
            is_default=False,
            is_temp=as_temp,
            expires_at=expires_at,
        )
        db.add(mb)
        db.flush()

        lbl_pref = ["临时邮箱", "常用邮箱"] if as_temp else ["常用邮箱"]
        lbl = (
            db.query(MailboxLabel)
            .filter(MailboxLabel.user_id == owner.id, MailboxLabel.name.in_(lbl_pref))
            .order_by(MailboxLabel.id.asc())
            .first()
        )
        if lbl:
            db.add(MailboxLabelMapping(mailbox_id=mb.id, label_id=lbl.id))

        try:
            provision_fn(dom.name, rec.prefix, strict=True)
        except provision_error_cls as exc:
            db.rollback()
            deprovision_fn(dom.name, rec.prefix, strict=False)
            raise HTTPException(status_code=500, detail=f"系统邮箱底层重建失败: {exc}")

        rec.restored_at = datetime.now(timezone.utc).replace(tzinfo=None)
        rec.restored_mailbox_id = mb.id
        db.commit()
        db.refresh(mb)
        return {
            "status": "restored",
            "id": mb.id,
            "address": mb.address,
            "owner_id": owner.id,
            "owner_username": owner.username,
            "is_temp": bool(mb.is_temp),
            "expires_at": format_utc_iso_fn(mb.expires_at) if mb.expires_at else None,
        }
