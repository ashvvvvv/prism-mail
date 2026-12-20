import base64
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
import secrets
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, Column, Integer, Float, String, Text, Boolean, DateTime, ForeignKey, UniqueConstraint, inspect, text, event
from sqlalchemy.orm import declarative_base, sessionmaker, relationship

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("PRISM_DATA_DIR", BASE_DIR)
os.makedirs(DATA_DIR, exist_ok=True)
_DEFAULT_DB_PATH = os.path.join(DATA_DIR, "prism_mail.db")
_LEGACY_DB_PATH = os.path.join(DATA_DIR, "seek_mail.db")
if not os.environ.get("PRISM_DATABASE_URL") and not os.path.exists(_DEFAULT_DB_PATH) and os.path.exists(_LEGACY_DB_PATH):
    for _ext in ("", "-wal", "-shm"):
        if os.path.exists(_LEGACY_DB_PATH + _ext):
            try:
                os.replace(_LEGACY_DB_PATH + _ext, _DEFAULT_DB_PATH + _ext)
            except Exception:
                pass
DATABASE_URL = os.environ.get("PRISM_DATABASE_URL") or f"sqlite:///{_DEFAULT_DB_PATH}"

SECRET_PREFIX = "enc:v1:"

if DATABASE_URL.startswith("sqlite"):
    _sqlite_kwargs = {"connect_args": {"check_same_thread": False, "timeout": 15}}
    if ":memory:" not in DATABASE_URL and DATABASE_URL != "sqlite://":
        _sqlite_kwargs.update(pool_size=20, max_overflow=40)
    engine = create_engine(DATABASE_URL, **_sqlite_kwargs)
else:
    engine = create_engine(DATABASE_URL)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    if engine.dialect.name == "sqlite":
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA busy_timeout=15000;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def _get_master_key_material() -> str:
    env_key = os.environ.get("PRISM_MASTER_KEY", "").strip()
    if env_key:
        return env_key
    key_path = os.path.join(DATA_DIR, ".master_key")
    if os.path.isfile(key_path):
        with open(key_path, "r", encoding="utf-8") as f:
            existing = f.read().strip()
        if existing:
            return existing
    raw_key = secrets.token_urlsafe(32)
    try:
        fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(raw_key)
        try:
            os.chmod(key_path, 0o600)
        except Exception:
            pass
        return raw_key
    except FileExistsError:
        with open(key_path, "r", encoding="utf-8") as f:
            return f.read().strip()


def _get_fernet() -> Fernet:
    derived = base64.urlsafe_b64encode(
        hashlib.sha256(_get_master_key_material().encode("utf-8")).digest()
    )
    return Fernet(derived)


def encrypt_secret(plain: str) -> str:
    if not plain:
        return ""
    if plain.startswith(SECRET_PREFIX):
        return plain
    token = _get_fernet().encrypt(plain.encode("utf-8")).decode("ascii")
    return f"{SECRET_PREFIX}{token}"


def decrypt_secret(stored: str) -> str:
    if not stored:
        return ""
    if not stored.startswith(SECRET_PREFIX):
        return stored
    token = stored[len(SECRET_PREFIX):]
    try:
        return _get_fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except Exception:
        return ""


def hash_api_key(raw_key: str) -> str:
    """Return lowercase SHA-256 hex digest of an API key for indexed constant-time lookup."""
    clean = (raw_key or "").strip()
    if not clean:
        return ""
    return hashlib.sha256(clean.encode("utf-8")).hexdigest()


class User(Base):
    """系统用户账号（admin 为主管理员，member 为受邀成员）"""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), default="admin", index=True)
    display_name = Column(String(100), default="个人管理员")
    email = Column(String(100), default="admin@example.com")
    avatar = Column(String(255), default="https://api.dicebear.com/7.x/bottts/svg?seed=prism_personal")
    role = Column(String(20), default="admin")
    is_active = Column(Boolean, default=True)
    theme_mode = Column(String(20), default="dark")
    sidebar_grouping_mode = Column(String(30), default="tags") # tags (多标签分组), domain_first (按域名资产), direct_group, role, status, flat
    settings_json = Column(Text, default="{}")
    password_hash = Column(String(255), default="")
    session_secret = Column(String(128), default="")
    api_key = Column(String(128), default="")
    api_key_hash = Column(String(64), default="", index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    domains = relationship("Domain", back_populates="user", cascade="all, delete-orphan")
    groups = relationship("MailboxGroup", back_populates="user", cascade="all, delete-orphan")
    mailbox_labels = relationship("MailboxLabel", back_populates="user", cascade="all, delete-orphan")
    tags = relationship("Tag", back_populates="user", cascade="all, delete-orphan")
    domain_grants = relationship("UserDomainGrant", back_populates="user", cascade="all, delete-orphan")

    @property
    def settings(self):
        return json.loads(self.settings_json) if self.settings_json else {}

    @settings.setter
    def settings(self, val):
        self.settings_json = json.dumps(val)


@event.listens_for(User, "before_insert")
@event.listens_for(User, "before_update")
def _sync_user_api_key_hash(mapper, connection, target):
    target.api_key_hash = hash_api_key(getattr(target, "api_key", "") or "")
    if getattr(target, "is_active", None) is None:
        target.is_active = True

class McpOAuthClient(Base):
    __tablename__ = "mcp_oauth_clients"

    id = Column(String(36), primary_key=True)
    metadata_enc = Column(Text, nullable=False)
    expires_at = Column(Integer, nullable=False, index=True)


class McpOAuthGrant(Base):
    """One consent transaction becomes one code, then one revocable token pair."""
    __tablename__ = "mcp_oauth_grants"

    id = Column(Integer, primary_key=True)
    client_id = Column(String(36), ForeignKey("mcp_oauth_clients.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    credentials_hash = Column(String(64), nullable=False)
    resource = Column(Text, nullable=False)
    redirect_uri = Column(Text, nullable=False)
    allow_gemini_send = Column(Boolean, nullable=False, default=False, server_default="0")
    state = Column(Text)
    challenge = Column(String(43))
    consent_hash = Column(String(64), unique=True)
    code_hash = Column(String(64), unique=True)
    access_hash = Column(String(64), unique=True)
    refresh_hash = Column(String(64), unique=True)
    access_expires_at = Column(Integer)
    expires_at = Column(Integer, nullable=False, index=True)


class McpSendAttempt(Base):
    """Short-lived, cross-worker duplicate guard. No message content is stored."""
    __tablename__ = "mcp_send_attempts"

    fingerprint = Column(String(64), primary_key=True)
    expires_at = Column(Float(precision=53), nullable=False, index=True)


class Domain(Base):
    """下属绑定的独立域名"""
    __tablename__ = "domains"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    name = Column(String(100), unique=True, index=True, nullable=False) # e.g. "example.com", "mail.example.org"
    description = Column(String(200), default="")
    is_verified = Column(Boolean, default=True) # DNS 验证状态
    mx_record = Column(String(100), default="mail.example.com")
    spf_record = Column(String(255), default="v=spf1 mx ~all")
    dkim_selector = Column(String(50), default="default")
    dkim_public_key = Column(Text, default="v=DKIM1; k=rsa; p=YOUR_DKIM_PUBLIC_KEY")
    dmarc_record = Column(String(255), default="v=DMARC1; p=quarantine; pct=100")
    is_external = Column(Boolean, default=False) # True 为外部第三方邮箱托管域 (如 gmail.com, qq.com)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    user = relationship("User", back_populates="domains")
    mailboxes = relationship("Mailbox", back_populates="domain", cascade="all, delete-orphan")

class MailboxGroup(Base):
    """跨域自定义业务分组 (兼容旧版)"""
    __tablename__ = "mailbox_groups"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    name = Column(String(50), nullable=False)
    description = Column(String(200), default="")
    icon = Column(String(30), default="Folder")
    color = Column(String(20), default="#6366f1")
    sort_order = Column(Integer, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    user = relationship("User", back_populates="groups")
    mailboxes = relationship("Mailbox", back_populates="group")

class MailboxLabel(Base):
    """邮箱多标签实体 (一个邮箱可挂载多个标签，实现自由多重归属)"""
    __tablename__ = "mailbox_labels"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    name = Column(String(50), nullable=False) # e.g. "核心管理", "海外独立站", "售后客服", "AI机器人"
    description = Column(String(200), default="")
    icon = Column(String(30), default="Tag")
    color = Column(String(20), default="#6366f1")
    sort_order = Column(Integer, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    user = relationship("User", back_populates="mailbox_labels")
    mailboxes = relationship("Mailbox", secondary="mailbox_label_mappings", back_populates="labels")

class MailboxLabelMapping(Base):
    """邮箱与业务标签多对多关系表"""
    __tablename__ = "mailbox_label_mappings"

    id = Column(Integer, primary_key=True, index=True)
    mailbox_id = Column(Integer, ForeignKey("mailboxes.id", ondelete="CASCADE"), nullable=False, index=True)
    label_id = Column(Integer, ForeignKey("mailbox_labels.id", ondelete="CASCADE"), nullable=False, index=True)
    sort_order = Column(Integer, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

class Mailbox(Base):
    """各个域名下的专属邮箱"""
    __tablename__ = "mailboxes"

    id = Column(Integer, primary_key=True, index=True)
    domain_id = Column(Integer, ForeignKey("domains.id"), nullable=False)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True) # 邮箱归属用户 (一对一)
    group_id = Column(Integer, ForeignKey("mailbox_groups.id"), nullable=True) # 保持向下兼容
    role = Column(String(30), default="personal") # 职能：admin, billing, alert, bot, support, personal, disposable
    prefix = Column(String(50), nullable=False) # e.g. "admin", "billing", "service"
    address = Column(String(150), unique=True, index=True, nullable=False) # e.g. "admin@example.com"
    name = Column(String(100), nullable=False) # 备注名称
    is_default = Column(Boolean, default=False)
    is_vip = Column(Boolean, default=False)
    is_temp = Column(Boolean, default=False) # True 表示受 TTL 管理的临时邮箱
    expires_at = Column(DateTime, nullable=True, index=True) # 临时邮箱 UTC 过期时间
    sort_order = Column(Integer, default=0)
    unread_count = Column(Integer, default=0)
    is_external = Column(Boolean, default=False) # True 表示外部第三方 IMAP/SMTP 邮箱 (Gmail/QQ/163等)
    provider = Column(String(50), default="local") # local | gmail | qq | 163 | 126 | outlook | icloud | custom
    imap_host = Column(String(150), default="")
    imap_port = Column(Integer, default=993)
    smtp_host = Column(String(150), default="")
    smtp_port = Column(Integer, default=465)
    auth_password = Column(Text, default="")
    sync_status = Column(String(100), default="ok")
    sync_history = Column(Boolean, default=True) # True=逐步拉取历史旧邮件；False=仅同步接入后的新邮件
    imap_uidvalidity = Column(String(50), default="")
    imap_backfill_cursor = Column(Integer, default=0)
    imap_min_uid = Column(Integer, default=-1) # -1=未初始化基线；0=空收件箱基线；>0=仅拉取大于该UID的新邮件
    last_synced_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    domain = relationship("Domain", back_populates="mailboxes")
    owner = relationship("User", foreign_keys=[owner_id])
    group = relationship("MailboxGroup", back_populates="mailboxes")
    labels = relationship("MailboxLabel", secondary="mailbox_label_mappings", back_populates="mailboxes")
    mails = relationship("Mail", back_populates="mailbox", cascade="all, delete-orphan")

    def set_auth_password(self, plain: str) -> None:
        self.auth_password = encrypt_secret(plain or "")

    def get_auth_password(self) -> str:
        return decrypt_secret(self.auth_password or "")

class Mail(Base):
    """邮件数据表"""
    __tablename__ = "mails"
    __table_args__ = (
        UniqueConstraint("mailbox_id", "maildir_key", name="uq_mails_mailbox_maildir_key"),
    )

    id = Column(Integer, primary_key=True, index=True)
    mailbox_id = Column(Integer, ForeignKey("mailboxes.id"), index=True)
    folder = Column(String(30), default="inbox", index=True) # inbox, sent, trash, drafts, archive, junk
    sender = Column(String(150), nullable=False)
    recipient = Column(String(150), nullable=False)
    subject = Column(String(255), nullable=False)
    preview = Column(String(255), default="")
    body_html = Column(Text, default="")
    body_text = Column(Text, default="")
    has_attachments = Column(Boolean, default=False)
    attachments_json = Column(Text, default="[]")
    is_read = Column(Boolean, default=False)
    is_starred = Column(Boolean, default=False)
    is_deleted = Column(Boolean, default=False)
    tags_json = Column(Text, default="[]") # 邮件维度标签
    dkim_valid = Column(Boolean, default=True)
    spf_valid = Column(Boolean, default=True)
    maildir_key = Column(String(255), index=True, nullable=True)
    maildir_path = Column(String(500), nullable=True)
    message_id = Column(String(255), index=True, nullable=True)
    ai_summary_json = Column(Text, default="")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    received_at = Column(DateTime, index=True, nullable=True)

    mailbox = relationship("Mailbox", back_populates="mails")

    @property
    def tags(self):
        return json.loads(self.tags_json) if self.tags_json else []

    @tags.setter
    def tags(self, val):
        self.tags_json = json.dumps(val, ensure_ascii=False)

    @property
    def attachments(self):
        return json.loads(self.attachments_json) if self.attachments_json else []

    @property
    def ai_summary(self):
        if not self.ai_summary_json:
            return None
        try:
            return json.loads(self.ai_summary_json)
        except Exception:
            return None

    @ai_summary.setter
    def ai_summary(self, val):
        self.ai_summary_json = json.dumps(val, ensure_ascii=False) if val else ""


@event.listens_for(Mail, "before_insert")
def _default_mail_received_at(mapper, connection, target):
    if target.received_at is None:
        target.received_at = target.created_at or datetime.now(timezone.utc).replace(tzinfo=None)

class Tag(Base):
    """邮件维度的分类标签"""
    __tablename__ = "tags"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    name = Column(String(50), nullable=False)
    color = Column(String(20), default="#3b82f6")

    user = relationship("User", back_populates="tags")


class UserDomainGrant(Base):
    """管理员授予普通用户在指定域名下创建临时邮箱的权限与前缀策略"""
    __tablename__ = "user_domain_grants"
    __table_args__ = (
        UniqueConstraint("user_id", "domain_id", name="uq_user_domain_grant"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    domain_id = Column(Integer, ForeignKey("domains.id", ondelete="CASCADE"), nullable=False, index=True)
    allow_temp = Column(Boolean, default=True, nullable=False)
    prefix_mode = Column(String(30), default="random_only", nullable=False) # random_only | namespaced_custom
    namespace = Column(String(40), default="") # 可选自定义命名空间，留空则取规范化用户名
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    user = relationship("User", back_populates="domain_grants")
    domain = relationship("Domain")


class MailboxHistory(Base):
    """已过期或已删除邮箱的轻量历史记录（仅保留地址与备注元数据，便于日后重建与防跨人抢注）"""
    __tablename__ = "mailbox_history"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    username_snapshot = Column(String(50), default="")
    domain_id = Column(Integer, ForeignKey("domains.id", ondelete="SET NULL"), nullable=True)
    domain_name = Column(String(100), nullable=False, default="")
    prefix = Column(String(50), nullable=False)
    address = Column(String(150), nullable=False, index=True)
    name = Column(String(100), default="")
    is_temp = Column(Boolean, default=True)
    created_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    ended_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), index=True)
    end_reason = Column(String(30), default="expired") # expired | user_deleted | admin_deleted
    restored_at = Column(DateTime, nullable=True)
    restored_mailbox_id = Column(Integer, nullable=True)

_mig_logger = logging.getLogger("prism_mail.migration")

_COLUMN_MIGRATIONS = [
    ("mcp_oauth_grants", "allow_gemini_send", "ALTER TABLE mcp_oauth_grants ADD COLUMN allow_gemini_send BOOLEAN NOT NULL DEFAULT FALSE"),
    ("users", "sidebar_grouping_mode", "ALTER TABLE users ADD COLUMN sidebar_grouping_mode VARCHAR(30) DEFAULT 'tags'"),
    ("users", "settings_json", "ALTER TABLE users ADD COLUMN settings_json TEXT DEFAULT '{}'"),
    ("users", "password_hash", "ALTER TABLE users ADD COLUMN password_hash VARCHAR(255) DEFAULT ''"),
    ("users", "session_secret", "ALTER TABLE users ADD COLUMN session_secret VARCHAR(128) DEFAULT ''"),
    ("users", "api_key", "ALTER TABLE users ADD COLUMN api_key VARCHAR(128) DEFAULT ''"),
    ("users", "is_active", "ALTER TABLE users ADD COLUMN is_active BOOLEAN DEFAULT 1"),
    ("users", "api_key_hash", "ALTER TABLE users ADD COLUMN api_key_hash VARCHAR(64) DEFAULT ''"),
    ("mailbox_groups", "description", "ALTER TABLE mailbox_groups ADD COLUMN description VARCHAR(200) DEFAULT ''"),
    ("mailbox_groups", "icon", "ALTER TABLE mailbox_groups ADD COLUMN icon VARCHAR(30) DEFAULT 'Folder'"),
    ("mailbox_groups", "color", "ALTER TABLE mailbox_groups ADD COLUMN color VARCHAR(20) DEFAULT '#6366f1'"),
    ("mailbox_groups", "sort_order", "ALTER TABLE mailbox_groups ADD COLUMN sort_order INTEGER DEFAULT 0"),
    ("mailbox_groups", "created_at", "ALTER TABLE mailbox_groups ADD COLUMN created_at DATETIME"),
    ("mailboxes", "group_id", "ALTER TABLE mailboxes ADD COLUMN group_id INTEGER REFERENCES mailbox_groups(id)"),
    ("mailboxes", "owner_id", "ALTER TABLE mailboxes ADD COLUMN owner_id INTEGER REFERENCES users(id)"),
    ("mailboxes", "is_temp", "ALTER TABLE mailboxes ADD COLUMN is_temp BOOLEAN DEFAULT 0"),
    ("mailboxes", "expires_at", "ALTER TABLE mailboxes ADD COLUMN expires_at DATETIME"),
    ("mailboxes", "role", "ALTER TABLE mailboxes ADD COLUMN role VARCHAR(30) DEFAULT 'personal'"),
    ("mailboxes", "is_vip", "ALTER TABLE mailboxes ADD COLUMN is_vip BOOLEAN DEFAULT 0"),
    ("mailboxes", "sort_order", "ALTER TABLE mailboxes ADD COLUMN sort_order INTEGER DEFAULT 0"),
    ("mailbox_label_mappings", "sort_order", "ALTER TABLE mailbox_label_mappings ADD COLUMN sort_order INTEGER DEFAULT 0"),
    ("domains", "is_external", "ALTER TABLE domains ADD COLUMN is_external BOOLEAN DEFAULT 0"),
    ("mailboxes", "is_external", "ALTER TABLE mailboxes ADD COLUMN is_external BOOLEAN DEFAULT 0"),
    ("mailboxes", "provider", "ALTER TABLE mailboxes ADD COLUMN provider VARCHAR(50) DEFAULT 'local'"),
    ("mailboxes", "imap_host", "ALTER TABLE mailboxes ADD COLUMN imap_host VARCHAR(150) DEFAULT ''"),
    ("mailboxes", "imap_port", "ALTER TABLE mailboxes ADD COLUMN imap_port INTEGER DEFAULT 993"),
    ("mailboxes", "smtp_host", "ALTER TABLE mailboxes ADD COLUMN smtp_host VARCHAR(150) DEFAULT ''"),
    ("mailboxes", "smtp_port", "ALTER TABLE mailboxes ADD COLUMN smtp_port INTEGER DEFAULT 465"),
    ("mailboxes", "auth_password", "ALTER TABLE mailboxes ADD COLUMN auth_password VARCHAR(255) DEFAULT ''"),
    ("mailboxes", "sync_status", "ALTER TABLE mailboxes ADD COLUMN sync_status VARCHAR(100) DEFAULT 'ok'"),
    ("mailboxes", "sync_history", "ALTER TABLE mailboxes ADD COLUMN sync_history BOOLEAN DEFAULT 1"),
    ("mailboxes", "imap_uidvalidity", "ALTER TABLE mailboxes ADD COLUMN imap_uidvalidity VARCHAR(50) DEFAULT ''"),
    ("mailboxes", "imap_backfill_cursor", "ALTER TABLE mailboxes ADD COLUMN imap_backfill_cursor INTEGER DEFAULT 0"),
    ("mailboxes", "imap_min_uid", "ALTER TABLE mailboxes ADD COLUMN imap_min_uid INTEGER DEFAULT -1"),
    ("mailboxes", "last_synced_at", "ALTER TABLE mailboxes ADD COLUMN last_synced_at DATETIME"),
    ("mails", "is_deleted", "ALTER TABLE mails ADD COLUMN is_deleted BOOLEAN DEFAULT 0"),
    ("mails", "maildir_key", "ALTER TABLE mails ADD COLUMN maildir_key VARCHAR(255)"),
    ("mails", "maildir_path", "ALTER TABLE mails ADD COLUMN maildir_path VARCHAR(500)"),
    ("mails", "message_id", "ALTER TABLE mails ADD COLUMN message_id VARCHAR(255)"),
    ("mails", "ai_summary_json", "ALTER TABLE mails ADD COLUMN ai_summary_json TEXT DEFAULT ''"),
    ("mails", "received_at", "ALTER TABLE mails ADD COLUMN received_at DATETIME"),
]


def _table_names(conn, dialect_name: str) -> set[str]:
    if dialect_name == "sqlite":
        rows = conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()
        return {r[0] for r in rows}
    return set(inspect(conn).get_table_names())


def _table_columns(conn, dialect_name: str, table_name: str) -> set[str]:
    if dialect_name == "sqlite":
        rows = conn.execute(text(f'PRAGMA table_info("{table_name}")')).fetchall()
        return {r[1] for r in rows}
    return {col["name"] for col in inspect(conn).get_columns(table_name)}


def run_migrations_on_engine(target_engine) -> None:
    """Apply non-destructive schema migrations and conflict-preserving deduplication."""
    dialect_name = target_engine.dialect.name
    with target_engine.connect() as conn:
        existing_tables = _table_names(conn, dialect_name)
        cols_cache: dict[str, set[str]] = {}
        for table_name, col_name, alter_sql in _COLUMN_MIGRATIONS:
            if table_name not in existing_tables:
                continue
            if table_name not in cols_cache:
                cols_cache[table_name] = _table_columns(conn, dialect_name, table_name)
            if col_name not in cols_cache[table_name]:
                conn.execute(text(alter_sql))
                cols_cache[table_name].add(col_name)
        conn.commit()

        if "mails" in existing_tables:
            conn.execute(text("UPDATE mails SET received_at = COALESCE(created_at, CURRENT_TIMESTAMP) WHERE received_at IS NULL"))
            dups = conn.execute(text(
                "SELECT id, mailbox_id, maildir_key FROM mails "
                "WHERE maildir_key IS NOT NULL AND id NOT IN ("
                "  SELECT MIN(id) FROM mails WHERE maildir_key IS NOT NULL GROUP BY mailbox_id, maildir_key"
                ") ORDER BY id ASC"
            )).fetchall()
            if dups:
                conn.execute(text(
                    "CREATE TABLE IF NOT EXISTS migration_conflict_audit ("
                    "  id INTEGER PRIMARY KEY AUTOINCREMENT, "
                    "  mail_id INTEGER NOT NULL, "
                    "  mailbox_id INTEGER, "
                    "  original_maildir_key TEXT NOT NULL, "
                    "  renamed_maildir_key TEXT NOT NULL, "
                    "  migrated_at TEXT NOT NULL"
                    ")"
                ))
                now_iso = datetime.now(timezone.utc).isoformat()
                for mail_id, mb_id, orig_key in dups:
                    suffix = f"#conflict#{mail_id}"
                    renamed_key = f"{str(orig_key)[:255 - len(suffix)]}{suffix}"
                    conn.execute(
                        text("UPDATE mails SET maildir_key = :renamed WHERE id = :id"),
                        {"renamed": renamed_key, "id": mail_id},
                    )
                    conn.execute(
                        text(
                            "INSERT INTO migration_conflict_audit "
                            "(mail_id, mailbox_id, original_maildir_key, renamed_maildir_key, migrated_at) "
                            "VALUES (:mid, :mbid, :orig, :renamed, :ts)"
                        ),
                        {"mid": mail_id, "mbid": mb_id, "orig": str(orig_key), "renamed": renamed_key, "ts": now_iso},
                    )
                    _mig_logger.warning(
                        "Preserved duplicate mail row id=%s (mailbox_id=%s) by renaming maildir_key %r -> %r",
                        mail_id, mb_id, orig_key, renamed_key,
                    )

            for idx_stmt in [
                "CREATE INDEX IF NOT EXISTS ix_mails_maildir_key ON mails (maildir_key)",
                "CREATE INDEX IF NOT EXISTS ix_mails_message_id ON mails (message_id)",
                "CREATE INDEX IF NOT EXISTS ix_mails_received_at ON mails (received_at)",
                "CREATE INDEX IF NOT EXISTS ix_mails_mb_folder_received ON mails (mailbox_id, folder, is_deleted, received_at)",
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_mails_mailbox_maildir_key ON mails (mailbox_id, maildir_key)",
            ]:
                conn.execute(text(idx_stmt))
            conn.commit()

        # Data migration: If mailbox_labels is empty on a pre-labels DB, migrate once from mailbox_groups
        if {"mailbox_labels", "mailbox_groups", "mailboxes", "mailbox_label_mappings"} <= existing_tables:
            already_init = False
            if "users" in existing_tables:
                urow = conn.execute(text("SELECT settings_json FROM users ORDER BY id ASC LIMIT 1")).fetchone()
                if urow and urow[0]:
                    try:
                        already_init = bool(json.loads(urow[0]).get("default_labels_initialized"))
                    except Exception:
                        already_init = False
            res = conn.execute(text("SELECT count(*) FROM mailbox_labels")).fetchone()
            if not already_init and res and res[0] == 0:
                groups = conn.execute(text("SELECT id, user_id, name, description, icon, color, sort_order FROM mailbox_groups")).fetchall()
                for g in groups:
                    conn.execute(text(
                        "INSERT INTO mailbox_labels (id, user_id, name, description, icon, color, sort_order, created_at) "
                        "VALUES (:id, :user_id, :name, :description, :icon, :color, :sort_order, datetime('now'))"
                    ), {"id": g[0], "user_id": g[1], "name": g[2], "description": g[3], "icon": g[4], "color": g[5], "sort_order": g[6]})

                mbs = conn.execute(text("SELECT id, group_id FROM mailboxes WHERE group_id IS NOT NULL")).fetchall()
                for mb_id, grp_id in mbs:
                    conn.execute(text(
                        "INSERT INTO mailbox_label_mappings (mailbox_id, label_id, created_at) "
                        "VALUES (:mb_id, :lbl_id, datetime('now'))"
                    ), {"mb_id": mb_id, "lbl_id": grp_id})
                conn.commit()

        # Upgrade legacy verbose default group/label names in place without resurrecting deleted ones
        legacy_group_renames = [
            ("核心日常与管理", "常用邮箱"),
            ("AI Agent 自动化", "自动化"),
            ("监控与运维告警", "服务通知"),
            ("账单与财务结算", "账单订阅"),
        ]
        for tbl in ("mailbox_labels", "mailbox_groups"):
            if tbl in existing_tables:
                renamed_any = False
                for old_name, new_name in legacy_group_renames:
                    has_new = conn.execute(
                        text(f"SELECT 1 FROM {tbl} WHERE name = :new_name LIMIT 1"),
                        {"new_name": new_name},
                    ).fetchone()
                    if not has_new:
                        r = conn.execute(
                            text(f"UPDATE {tbl} SET name = :new_name WHERE name = :old_name"),
                            {"new_name": new_name, "old_name": old_name},
                        )
                        if r.rowcount:
                            renamed_any = True
                if renamed_any:
                    conn.commit()

        if "mailboxes" in existing_tables:
            r_mb = conn.execute(
                text("UPDATE mailboxes SET name = '主邮箱' WHERE prefix = 'admin' AND name = '默认主邮箱'")
            )
            if r_mb.rowcount:
                conn.commit()

        # Encrypt legacy plaintext external mailbox passwords in place
        if "mailboxes" in existing_tables:
            rows = conn.execute(
                text("SELECT id, auth_password FROM mailboxes WHERE auth_password IS NOT NULL AND auth_password != ''")
            ).fetchall()
            migrated = False
            for mb_id, raw_pwd in rows:
                if raw_pwd and not str(raw_pwd).startswith(SECRET_PREFIX):
                    conn.execute(
                        text("UPDATE mailboxes SET auth_password = :enc WHERE id = :id"),
                        {"enc": encrypt_secret(str(raw_pwd)), "id": mb_id},
                    )
                    migrated = True
            if migrated:
                conn.commit()

        # Multi-user backfills & indexes (non-destructive)
        if "users" in existing_tables:
            conn.execute(text("UPDATE users SET is_active = 1 WHERE is_active IS NULL"))
            u_rows = conn.execute(
                text("SELECT id, api_key, api_key_hash FROM users WHERE api_key IS NOT NULL AND api_key != ''")
            ).fetchall()
            u_changed = False
            for uid, raw_k, cur_h in u_rows:
                expected_h = hash_api_key(str(raw_k))
                if expected_h and cur_h != expected_h:
                    conn.execute(
                        text("UPDATE users SET api_key_hash = :h WHERE id = :id"),
                        {"h": expected_h, "id": uid},
                    )
                    u_changed = True
            for idx_stmt in [
                "CREATE INDEX IF NOT EXISTS ix_users_username ON users (username)",
                "CREATE INDEX IF NOT EXISTS ix_users_api_key_hash ON users (api_key_hash)",
            ]:
                conn.execute(text(idx_stmt))
            if dialect_name == "sqlite":
                dup_u = conn.execute(
                    text("SELECT LOWER(username), COUNT(*) FROM users GROUP BY LOWER(username) HAVING COUNT(*) > 1")
                ).fetchone()
                if not dup_u:
                    conn.execute(
                        text("CREATE UNIQUE INDEX IF NOT EXISTS uq_users_username_nocase ON users (username COLLATE NOCASE)")
                    )
            if u_changed or True:
                conn.commit()

        if "mailboxes" in existing_tables:
            conn.execute(text("UPDATE mailboxes SET is_temp = 0 WHERE is_temp IS NULL"))
            if "users" in existing_tables:
                primary = conn.execute(
                    text("SELECT id FROM users ORDER BY CASE WHEN LOWER(role) = 'admin' THEN 0 ELSE 1 END, id ASC LIMIT 1")
                ).fetchone()
                if primary:
                    conn.execute(
                        text("UPDATE mailboxes SET owner_id = :aid WHERE owner_id IS NULL"),
                        {"aid": primary[0]},
                    )
            for idx_stmt in [
                "CREATE INDEX IF NOT EXISTS ix_mailboxes_owner_id ON mailboxes (owner_id)",
                "CREATE INDEX IF NOT EXISTS ix_mailboxes_temp_expires ON mailboxes (is_temp, expires_at)",
            ]:
                conn.execute(text(idx_stmt))
            conn.commit()


def init_db():
    Base.metadata.create_all(bind=engine)
    if DATABASE_URL.startswith("sqlite:///"):
        db_file = DATABASE_URL[len("sqlite:///"):]
        if db_file and os.path.isfile(db_file):
            try:
                os.chmod(db_file, 0o600)
            except OSError:
                pass
    run_migrations_on_engine(engine)
