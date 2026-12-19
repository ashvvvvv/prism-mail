"""Optional, single-resource OAuth for remote MCP. No credential is an API key.

Use the installed MCP SDK for client registration, client authentication, PKCE
verification, token responses and revocation. PrismMail owns browser consent,
the exact callback allowlist, grant storage and mailbox authorization.
"""
from contextvars import ContextVar
import hashlib
import html
import os
import re
import secrets
import time
from urllib.parse import urlencode, urlsplit

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from mcp.server.auth.handlers.authorize import AuthorizationRequest
from mcp.server.auth.handlers.register import RegistrationHandler
from mcp.server.auth.handlers.revoke import RevocationHandler
from mcp.server.auth.handlers.token import TokenHandler
from mcp.server.auth.middleware.client_auth import ClientAuthenticator
from mcp.server.auth.provider import (
    AccessToken, AuthorizationCode, RefreshToken, RegistrationError, TokenError,
)
from mcp.server.auth.settings import ClientRegistrationOptions
from mcp.server.transport_security import RequestBodyLimitMiddleware
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import ValidationError
from sqlalchemy import delete, func, select, update
from starlette.concurrency import run_in_threadpool

from database import (
    McpOAuthClient as Client, McpOAuthGrant as Grant, SessionLocal, User,
    decrypt_secret, encrypt_secret,
)

READ_ONLY = ContextVar("prism_oauth_read_only", default=False)
READ_TOOLS = frozenset({"list_mailboxes", "search_mails", "read_mail"})
SCOPE = "mcp"
ACCESS_TTL = 3600
REFRESH_TTL = 30 * 86400
CLIENT_TTL = 90 * 86400
MAX_CLIENTS = 1024
RESOURCE_METADATA = "/.well-known/oauth-protected-resource"
SERVER_METADATA = "/.well-known/oauth-authorization-server"
PUBLIC_PATHS = frozenset({
    RESOURCE_METADATA, RESOURCE_METADATA + "/mcp", SERVER_METADATA,
    "/oauth/register", "/oauth/token", "/oauth/revoke",
})
CONSENT_PATH = "/oauth/authorize"
APPROVE_PATH = "/oauth/decision"
REVOKE_ALL_PATH = "/api/auth/revoke-mcp-oauth"
# Google's /r/ and /a/ relays use per-user, per-connector callback paths.
# This pattern only admits registrations. Each flow still uses an exact URI.
GEMINI_CALLBACK = re.compile(
    r"https://oauth-redirect(?:-sandbox|-test)?\.googleusercontent\.com/"
    r"[ra]/user_bound_custom-mcp-[0-9]{1,32}(?:-[A-Za-z0-9._-]{1,240})?"
)


class _OAuthBodyLimit:
    def __init__(self, app):
        self.app = app
        self.limited = RequestBodyLimitMiddleware(app, max_body_size=16384)

    async def __call__(self, scope, receive, send):
        bounded = scope["type"] == "http" and scope["path"].startswith("/oauth/")
        await (self.limited if bounded else self.app)(scope, receive, send)


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _credentials(user: User) -> str:
    # Changing a password/session secret or rotating the API key ends all grants.
    return _digest(f"{user.session_secret}:{user.password_hash}:{user.api_key}")


def _error(error: str = "invalid_request", status: int = 400):
    return JSONResponse({"error": error}, status_code=status)


def _https(url: str) -> bool:
    parts = urlsplit(url)
    return (
        url.startswith("https://") and bool(parts.hostname) and parts.username is None
        and parts.port != 0 and url.isascii() and url.isprintable()
        and not any(c in url for c in " \\?#*,") and len(url) <= 1024
    )


def configured_server():
    gemini = os.getenv("PRISM_MCP_OAUTH_GEMINI", "") == "1"
    allowed = {v.strip() for v in os.getenv("PRISM_MCP_OAUTH_REDIRECT_URIS", "").split(",") if v.strip()}
    if not (allowed or gemini):
        return None
    issuer = os.getenv("PRISM_PUBLIC_ORIGIN", "").strip().rstrip("/")
    if not _https(issuer) or urlsplit(issuer).path:
        raise ValueError("MCP OAuth requires one HTTPS origin in PRISM_PUBLIC_ORIGIN")
    if not all(_https(uri) and urlsplit(uri).path for uri in allowed):
        raise ValueError("PRISM_MCP_OAUTH_REDIRECT_URIS requires exact HTTPS callback URLs")
    return McpOAuth(issuer.lower(), allowed, gemini)


class McpOAuth:
    def __init__(self, issuer: str, allowed: set[str], gemini: bool):
        self.issuer = issuer
        self.host = urlsplit(issuer).netloc
        self.resource = issuer + "/mcp"
        self.allowed = allowed
        self.gemini = gemini
        self.challenge = f'Bearer resource_metadata="{issuer}{RESOURCE_METADATA}/mcp", scope="{SCOPE}"'

    def accepts(self, url: str) -> bool:
        return url in self.allowed or (self.gemini and GEMINI_CALLBACK.fullmatch(url) is not None)

    def install(self, app: FastAPI, cookie_name: str):
        self.cookie_name = cookie_name
        app.add_middleware(_OAuthBodyLimit)

        @app.get(RESOURCE_METADATA, include_in_schema=False)
        @app.get(RESOURCE_METADATA + "/mcp", include_in_schema=False)
        def resource_metadata():
            return {
                "resource": self.resource, "authorization_servers": [self.issuer],
                "scopes_supported": [SCOPE], "bearer_methods_supported": ["header"],
                "resource_name": "PrismMail",
            }

        @app.get(SERVER_METADATA, include_in_schema=False)
        def server_metadata():
            return {
                "issuer": self.issuer,
                "authorization_endpoint": self.issuer + CONSENT_PATH,
                "registration_endpoint": self.issuer + "/oauth/register",
                "token_endpoint": self.issuer + "/oauth/token",
                "revocation_endpoint": self.issuer + "/oauth/revoke",
                "response_types_supported": ["code"],
                "grant_types_supported": ["authorization_code", "refresh_token"],
                "code_challenge_methods_supported": ["S256"],
                "token_endpoint_auth_methods_supported": ["client_secret_post"],
                "revocation_endpoint_auth_methods_supported": ["client_secret_post"],
                "scopes_supported": [SCOPE],
            }

        registration = RegistrationHandler(self, ClientRegistrationOptions(
            enabled=True, valid_scopes=[SCOPE], default_scopes=[SCOPE],
            client_secret_expiry_seconds=CLIENT_TTL,
        ))
        auth = ClientAuthenticator(self)
        token = TokenHandler(self, auth)
        revoke = RevocationHandler(self, auth)

        @app.post("/oauth/register", include_in_schema=False)
        async def register(request: Request):
            # Compare the submitted strings before the SDK normalizes URLs.
            try:
                data = await request.json()
            except (ValueError, RecursionError):
                return _error("invalid_client_metadata")
            urls = data.get("redirect_uris") if isinstance(data, dict) else None
            if not isinstance(urls, list) or not 1 <= len(urls) <= 8 or not all(
                isinstance(u, str) and self.accepts(u) for u in urls
            ):
                return _error("invalid_redirect_uri")
            return await registration.handle(request)

        @app.post("/oauth/token", include_in_schema=False)
        @app.post("/oauth/revoke", include_in_schema=False)
        async def exchange(request: Request):
            content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
            if content_type != "application/x-www-form-urlencoded":
                return _error()
            form = await request.form()
            if len(form) != len(form.multi_items()):
                return _error()
            if request.url.path == "/oauth/revoke":
                return await revoke.handle(request)
            if form.get("resource", self.resource) != self.resource:
                return _error("invalid_target")
            if form.get("scope", SCOPE) != SCOPE:
                return _error("invalid_scope")
            if form.get("grant_type") == "authorization_code":
                if not self.accepts(form.get("redirect_uri", "")):
                    return _error("invalid_grant")
                if not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", form.get("code_verifier", "")):
                    return _error()
            return await token.handle(request)

        app.add_api_route(CONSENT_PATH, self.authorize, methods=["GET"], include_in_schema=False)
        app.add_api_route(APPROVE_PATH, self.decide, methods=["POST"], include_in_schema=False)

        @app.post(REVOKE_ALL_PATH, include_in_schema=False)
        def revoke_all(request: Request):
            with SessionLocal() as db:
                db.execute(delete(Grant).where(Grant.user_id == request.state.user_id))
                db.commit()
            return {"status": "ok"}

    async def register_client(self, client: OAuthClientInformationFull):
        if (client.token_endpoint_auth_method != "client_secret_post"
                or not client.client_secret or client.scope != SCOPE
                or set(client.grant_types) - {"authorization_code", "refresh_token"}
                or client.response_types != ["code"]):
            raise RegistrationError("invalid_client_metadata")
        if not all(self.accepts(str(uri)) for uri in client.redirect_uris):
            raise RegistrationError("invalid_redirect_uri")

        def save():
            # Keep only the registration fields needed for client authentication.
            record = client.model_dump_json(include={
                "client_id", "client_secret", "client_secret_expires_at", "grant_types",
                "token_endpoint_auth_method", "redirect_uris", "scope",
            })
            with SessionLocal() as db:
                db.execute(delete(Client).where(Client.expires_at <= int(time.time())))
                if (db.scalar(select(func.count(Client.id))) or 0) >= MAX_CLIENTS:
                    db.commit()
                    raise RegistrationError("invalid_client_metadata")
                db.add(Client(id=client.client_id, metadata_enc=encrypt_secret(record),
                              expires_at=client.client_secret_expires_at))
                db.commit()
        await run_in_threadpool(save)

    def _client(self, client_id):
        with SessionLocal() as db:
            row = db.get(Client, client_id)
            if not row or row.expires_at <= time.time():
                return None
            data = decrypt_secret(row.metadata_enc)
            if not data:
                return None
            client = OAuthClientInformationFull.model_validate_json(data)
            if client.client_id == client_id and all(self.accepts(str(u)) for u in client.redirect_uris):
                return client
            return None

    async def get_client(self, client_id):
        return await run_in_threadpool(self._client, client_id)

    def _ticket_hash(self, request, ticket):
        return _digest(request.cookies[self.cookie_name] + ":" + ticket)

    def authorize(self, request: Request):
        params = request.query_params
        if len(params) != len(params.multi_items()) or len(request.url.query) > 8192:
            return _error()
        try:
            auth = AuthorizationRequest.model_validate(dict(params))
        except ValidationError:
            return _error()
        if params.get("code_challenge_method") != "S256" or not re.fullmatch(
            r"[A-Za-z0-9_-]{43}", auth.code_challenge
        ):
            return _error()
        if auth.resource not in (None, self.resource):
            return _error("invalid_target")
        if auth.scope not in (None, SCOPE):
            return _error("invalid_scope")
        client = self._client(auth.client_id)
        if not client or params.get("redirect_uri") not in {str(u) for u in client.redirect_uris}:
            return _error()
        callback = params["redirect_uri"]
        ticket = secrets.token_urlsafe(32)
        now = int(time.time())
        with SessionLocal() as db:
            user = db.get(User, request.state.user_id)
            if not user or not user.is_active:
                return _error("access_denied", 403)
            name = user.username
            db.execute(delete(Grant).where(Grant.expires_at <= now))
            db.add(Grant(
                user_id=user.id, credentials_hash=_credentials(user), resource=self.resource,
                client_id=client.client_id, redirect_uri=callback, state=auth.state,
                challenge=auth.code_challenge, consent_hash=self._ticket_hash(request, ticket),
                expires_at=now + 300,
            ))
            db.commit()

        # No JS, third-party content, client-supplied branding, or bearer tokens.
        return HTMLResponse(f"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>只读授权 · PrismMail</title>
<style>
:root{{color-scheme:light dark}}
body{{max-width:32rem;margin:10vh auto;padding:1.4rem;font:1rem/1.65 system-ui;color:#192843}}
h1{{font-size:1.5rem;line-height:1.25;text-wrap:balance}}code{{overflow-wrap:anywhere}}form{{display:flex;gap:1rem}}
button{{font:inherit;padding:.5rem 1rem;border:0;border-radius:.6rem;cursor:pointer}}
button[value=allow]{{background:#1557b5;color:white}}
@media(prefers-color-scheme:dark){{body{{background:#111318;color:#e6eaf2}}button[value=deny]{{background:#252a34;color:#e6eaf2}}button[value=allow]{{background:#2563eb}}}}
</style>
<main><strong>PrismMail</strong><h1>允许此应用读取邮件吗？</h1>
<p>当前账号 <b>{html.escape(name)}</b>。授权后，应用可列出邮箱、搜索和阅读邮件，包括邮件中的验证码和登录链接。
范围受账号的邮箱白名单限制。应用无法更改邮件、发信、开通邮箱或触发外部同步。</p>
<p>请核对应用的回调地址，确认是你发起的连接。</p>
<p><code>{html.escape(callback)}</code></p>
<p>授权最长有效 30 天，可在「账户与 MCP」中提前撤销。</p>
<form method="post" action="{APPROVE_PATH}">
<input type="hidden" name="ticket" value="{ticket}">
<button name="decision" value="deny">拒绝</button>
<button name="decision" value="allow">允许只读访问</button>
</form></main></html>""", headers={
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
                                       "base-uri 'none'; frame-ancestors 'none'",
        })

    def decide(self, request: Request, ticket: str = Form(...), decision: str = Form(...)):
        if decision not in ("allow", "deny") or len(ticket) != 43:
            return _error()
        now = int(time.time())
        with SessionLocal() as db:
            pending = db.query(Grant).filter(
                Grant.consent_hash == self._ticket_hash(request, ticket),
                Grant.user_id == request.state.user_id, Grant.expires_at > now,
                Grant.resource == self.resource,
            )
            grant = pending.first()
            if not grant or not self.accepts(grant.redirect_uri):
                return _error("access_denied", 403)
            callback = grant.redirect_uri
            fields = {"state": grant.state} if grant.state is not None else {}
            if decision == "deny":
                fields["error"] = "access_denied"
                changed = pending.delete(synchronize_session=False)
            else:
                fields["code"] = secrets.token_urlsafe(32)
                changed = pending.update({
                    Grant.consent_hash: None, Grant.state: None, Grant.expires_at: now + 90,
                    Grant.code_hash: _digest(fields["code"]),
                }, synchronize_session=False)
            if changed != 1:
                return _error("access_denied", 403)
            db.commit()
        return RedirectResponse(callback + "?" + urlencode(fields), status_code=303)

    def _valid(self, db, column, value, client_id=None):
        now = int(time.time())
        q = db.query(Grant).filter(
            column == _digest(value), Grant.expires_at > now,
            Grant.resource == self.resource,
        )
        if client_id is not None:
            q = q.filter(Grant.client_id == client_id)
        if column is Grant.access_hash:
            q = q.filter(Grant.access_expires_at > now)
        row = q.first()
        if row and self.accepts(row.redirect_uri):
            user = db.get(User, row.user_id)
            if user and user.is_active and user.password_hash and row.credentials_hash == _credentials(user):
                return row
        return None

    def authenticate(self, token: str):
        with SessionLocal() as db:
            row = self._valid(db, Grant.access_hash, token)
            return row.user_id if row else None

    def _load(self, column, value, client_id=None):
        with SessionLocal() as db:
            row = self._valid(db, column, value, client_id)
            if not row:
                return None
            common = dict(client_id=row.client_id, resource=self.resource, scopes=[SCOPE],
                          subject=str(row.user_id))
            if column is Grant.code_hash:
                return AuthorizationCode(
                    **common, code=value, expires_at=row.expires_at, code_challenge=row.challenge,
                    redirect_uri=row.redirect_uri, redirect_uri_provided_explicitly=True,
                )
            if column is Grant.refresh_hash:
                return RefreshToken(**common, token=value, expires_at=row.expires_at)
            return AccessToken(**common, token=value, expires_at=row.access_expires_at)

    async def load_authorization_code(self, client, authorization_code):
        return await run_in_threadpool(self._load, Grant.code_hash, authorization_code, client.client_id)

    async def load_access_token(self, token):
        return await run_in_threadpool(self._load, Grant.access_hash, token)

    async def load_refresh_token(self, client, refresh_token):
        return await run_in_threadpool(self._load, Grant.refresh_hash, refresh_token, client.client_id)

    def _issue(self, client, value, *, refreshing=False):
        # TokenHandler already checked the client, redirect, scope and S256.
        # Consume the code atomically, including across multiple worker processes.
        column = Grant.refresh_hash if refreshing else Grant.code_hash
        now = int(time.time())
        with SessionLocal() as db:
            row = self._valid(db, column, value, client.client_id)
            if not row:
                return None
            # Stable refresh tokens for confidential clients, with a hard deadline.
            refresh = value if refreshing else (
                secrets.token_urlsafe(32) if "refresh_token" in client.grant_types else None
            )
            end = row.expires_at if refreshing else min(
                now + (REFRESH_TTL if refresh else ACCESS_TTL), client.client_secret_expires_at
            )
            if end <= now:
                return None
            access = "pm_at_" + secrets.token_urlsafe(32)
            expires = min(end, now + ACCESS_TTL)
            changed = db.execute(update(Grant).where(
                Grant.id == row.id, column == _digest(value), Grant.expires_at > now,
            ).values(
                code_hash=None, challenge=None, access_hash=_digest(access),
                access_expires_at=expires, expires_at=end,
                refresh_hash=_digest(refresh) if refresh else None,
            )).rowcount
            if changed != 1:
                return None
            db.commit()
            return OAuthToken(access_token=access, refresh_token=refresh, scope=SCOPE,
                              expires_in=expires - now)

    async def exchange_authorization_code(self, client, authorization_code):
        pair = await run_in_threadpool(self._issue, client, authorization_code.code)
        if pair is None:
            raise TokenError("invalid_grant")
        return pair

    async def exchange_refresh_token(self, client, refresh_token, scopes):
        pair = await run_in_threadpool(self._issue, client, refresh_token.token, refreshing=True)
        if pair is None:
            raise TokenError("invalid_grant")
        return pair

    async def revoke_token(self, token):
        def revoke():
            column = Grant.refresh_hash if isinstance(token, RefreshToken) else Grant.access_hash
            with SessionLocal() as db:
                db.execute(delete(Grant).where(
                    Grant.client_id == token.client_id, column == _digest(token.token)
                ))
                db.commit()
        await run_in_threadpool(revoke)
