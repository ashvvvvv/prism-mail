"""Exercise the real auth middleware and Streamable HTTP, without external services."""
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import re
import secrets
import time
from urllib.parse import parse_qs, urlsplit
from unittest.mock import MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from starlette.routing import Route

import test_mcp_and_hardening as rpc
import test_security_and_api as fx
import mcp_oauth as oauth
import wordmark_assets

dbm = fx.database
auth = fx.auth_portal
ORIGIN = "https://mail.example.com"
RESOURCE = ORIGIN + "/mcp"
CALLBACK = "https://client.example.org/return"
VERIFIER = "x" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")


@pytest.fixture
def site(monkeypatch):
    fx._reset_rate_limits()
    monkeypatch.delenv("PRISM_MCP_OAUTH_GEMINI", raising=False)
    monkeypatch.delenv("PRISM_MCP_OAUTH_GEMINI_SEND", raising=False)
    monkeypatch.setenv("PRISM_DISABLE_BACKGROUND_SYNC", "1")
    monkeypatch.setenv("PRISM_PUBLIC_ORIGIN", ORIGIN)
    monkeypatch.setenv("PRISM_MCP_OAUTH_REDIRECT_URIS", CALLBACK + ",https://client.example.org/other")
    app = FastAPI()
    auth.register_auth_middleware_and_routes(app)
    app.router.routes.append(Route("/mcp", endpoint=fx.main.mcp_asgi_app))
    with dbm.SessionLocal() as db:
        user = dbm.User(username="oauth-test", role="member", password_hash=secrets.token_hex(32),
                        session_secret=secrets.token_hex(32), api_key=auth.generate_api_key())
        db.add(user)
        db.commit()
        uid, session = user.id, auth.create_session_token(user)
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as web:
        web.cookies.set(auth.COOKIE_NAME, session)
        yield web, uid
    fx._reset_rate_limits()
    with dbm.SessionLocal() as db:
        db.query(oauth.Grant).filter_by(user_id=uid).delete()
        db.query(oauth.Client).delete()
        for domain in db.query(dbm.Domain).filter_by(user_id=uid):
            db.delete(domain)
        db.flush()
        db.delete(db.get(dbm.User, uid))
        db.commit()


def register(web):
    response = web.post("/oauth/register", json={
        "redirect_uris": [CALLBACK], "token_endpoint_auth_method": "client_secret_post",
        "grant_types": ["authorization_code", "refresh_token"],
    })
    assert response.status_code == 201, response.text
    data = response.json()
    return {k: data[k] for k in ("client_id", "client_secret")}


def params(client):
    return dict(response_type="code", client_id=client["client_id"], redirect_uri=CALLBACK,
                resource=RESOURCE, scope="mcp", state="round trip / + &", code_challenge=CHALLENGE,
                code_challenge_method="S256")


def ticket(web, client):
    consent = web.get("/oauth/authorize", params=params(client))
    assert consent.status_code == 200, consent.text
    assert CALLBACK in consent.text and client["client_secret"] not in consent.text
    assert consent.headers["cache-control"] == "no-store"
    return re.search(r'name="ticket" value="([^"]+)"', consent.text)[1]


def decide(web, nonce, decision="allow", origin=ORIGIN, *, send=False):
    data = dict(ticket=nonce, decision=decision)
    if send:
        data["send"] = "1"
    return web.post("/oauth/decision", data=data,
                    headers={"Origin": origin})


def code_form(web, client, *, send=False):
    nonce = ticket(web, client)
    response = decide(web, nonce, send=send)
    assert response.status_code == 303
    assert response.headers["location"].startswith(CALLBACK + "?")
    result = parse_qs(urlsplit(response.headers["location"]).query)
    assert result["state"] == [params(client)["state"]]
    assert decide(web, nonce).status_code == 403
    return dict(**client, grant_type="authorization_code", code=result["code"][0],
                redirect_uri=CALLBACK, code_verifier=VERIFIER, resource=RESOURCE)


def issue(web, client, *, send=False):
    response = web.post("/oauth/token", data=code_form(web, client, send=send))
    assert response.status_code == 200, response.text
    return response.json()


def test_opt_in_and_metadata(site, monkeypatch):
    web, _ = site
    plain = TestClient(fx.main.app, follow_redirects=False)
    assert plain.get("/mcp").headers["www-authenticate"] == "Bearer"
    assert plain.get(oauth.SERVER_METADATA).status_code == 302
    challenge = web.get("/mcp")
    assert challenge.status_code == 401
    assert f'resource_metadata="{ORIGIN}{oauth.RESOURCE_METADATA}/mcp"' in challenge.headers["www-authenticate"]
    for path in (oauth.RESOURCE_METADATA, oauth.RESOURCE_METADATA + "/mcp"):
        assert web.get(path).json()["resource"] == RESOURCE
    meta = web.get(oauth.SERVER_METADATA).json()
    assert meta["issuer"] == ORIGIN and meta["code_challenge_methods_supported"] == ["S256"]
    assert meta["registration_endpoint"] == ORIGIN + "/oauth/register"
    assert web.get(oauth.SERVER_METADATA, headers={"Host": "other.example"}).status_code == 400
    assert web.get("http://mail.example.com" + oauth.SERVER_METADATA).status_code == 400
    assert web.get("/api/auth/me").json()["mcp_oauth_resource"] == RESOURCE
    monkeypatch.setenv("PRISM_MCP_OAUTH_REDIRECT_URIS", "https://*.example.org/return")
    with pytest.raises(ValueError):
        oauth.configured_server()


def test_only_registered_callbacks_and_exact_resource(site):
    web, _ = site
    for bad in [CALLBACK + "/extra", CALLBACK + "#x", CALLBACK + "?a=b", CALLBACK.replace("https", "http")]:
        assert web.post("/oauth/register", json={"redirect_uris": [bad]}).status_code == 400
    client = register(web)
    for change in (
        {"redirect_uri": "https://client.example.org/other"}, {"scope": "write"},
        {"resource": ORIGIN + "/api/agent"}, {"code_challenge_method": "plain"},
        {"code_challenge": "short"}, {"client_id": "unknown"},
    ):
        r = web.get("/oauth/authorize", params={**params(client), **change})
        assert r.status_code == 400 and "location" not in r.headers
    with TestClient(web.app, base_url=ORIGIN, follow_redirects=False) as guest:
        r = guest.get("/oauth/authorize", params=params(client))
        assert r.status_code == 302 and r.headers["location"].startswith("/login?next=")


def test_consent_is_session_bound_and_can_be_denied(site):
    web, uid = site
    client = register(web)
    nonce = ticket(web, client)
    assert decide(web, nonce, origin="https://foreign.example").status_code == 403
    with dbm.SessionLocal() as db:
        second = auth.create_session_token(db.get(dbm.User, uid))
    with TestClient(web.app, base_url=ORIGIN, follow_redirects=False) as other:
        other.cookies.set(auth.COOKIE_NAME, second)
        assert decide(other, nonce).status_code == 403
    denied = decide(web, nonce, decision="deny")
    assert parse_qs(urlsplit(denied.headers["location"]).query) == {
        "error": ["access_denied"], "state": [params(client)["state"]],
    }
    assert decide(web, nonce).status_code == 403


def test_pkce_bindings_and_single_use(site):
    web, uid = site
    client = register(web)
    form = code_form(web, client)
    for change in (
        {"code_verifier": "y" * 64}, {"code_verifier": ""},
        {"redirect_uri": "https://client.example.org/other"}, {"resource": ORIGIN + "/"},
        {"client_secret": "invalid"}, register(web),
    ):
        assert web.post("/oauth/token", data={**form, **change}).status_code in (400, 401)
    response = web.post("/oauth/token", data=form)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert web.post("/oauth/token", data=form).json()["error"] == "invalid_grant"
    with dbm.SessionLocal() as db:
        row = db.query(oauth.Grant).filter_by(user_id=uid).one()
        assert row.code_hash is None and row.consent_hash is None
        assert row.access_hash != response.json()["access_token"]
        assert row.refresh_hash != response.json()["refresh_token"]
        assert client["client_secret"] not in db.get(oauth.Client, client["client_id"]).metadata_enc


def test_oauth_limited_to_read_tools_and_mcp(site):
    web, uid = site
    client = register(web)
    token = issue(web, client)["access_token"]
    with dbm.SessionLocal() as db:
        api_key = db.get(dbm.User, uid).api_key
    with TestClient(web.app, base_url=ORIGIN, follow_redirects=False) as agent:
        tools = rpc._rpc_post(agent, token, "tools/list", {}).json()["result"]["tools"]
        assert {t["name"] for t in tools} == {"list_mailboxes", "search_mails", "read_mail"}
        assert rpc._tool_payload(rpc._call_mcp_tool(agent, token, "list_mailboxes"))["total"] == 0
        for name in ("create_mailbox", "create_draft", "triage_mails", "wait_for_code", "read_attachment", "send_mail"):
            result = rpc._call_mcp_tool(agent, token, name)
            assert "read-only" in rpc._tool_error_text(result)
        assert agent.get("/api/auth/me", headers=rpc._mcp_headers(token)).status_code == 401
        assert agent.get("/api/agent/mails", headers=rpc._mcp_headers(token)).status_code == 401
        assert agent.get("/mcp", headers={"X-API-Key": token}).status_code == 401
        legacy_tools = rpc._rpc_post(agent, api_key, "tools/list", {}).json()["result"]["tools"]
        assert "create_draft" in {t["name"] for t in legacy_tools}


GEMINI = "https://oauth-redirect.googleusercontent.com/r/user_bound_custom-mcp-1a2b3c4d5e6f7890abcdef01"
MESSAGE = dict(from_address="me@out.example", to="reader@example.org", subject="Meeting", text="Hello, 测试")


@pytest.fixture
def gemini(site, monkeypatch, request):
    browser, uid = site
    callback, enabled = getattr(request, "param", (GEMINI, True))
    monkeypatch.setitem(globals(), "CALLBACK", callback)
    monkeypatch.setenv("PRISM_MCP_OAUTH_GEMINI", "1")
    if enabled:
        monkeypatch.setenv("PRISM_MCP_OAUTH_GEMINI_SEND", "1")
    smtp = MagicMock()
    monkeypatch.setattr(fx.main.smtplib, "SMTP", smtp)
    monkeypatch.setattr(fx.main.smtplib, "SMTP_SSL", smtp)
    with dbm.SessionLocal() as db:
        user = db.get(dbm.User, uid)
        user.settings = {"admin_cap": {"can_send": True, "allow_agent_send": True},
                         "agent_policy": {"allow_send": False, "allowed_addresses": [
                             "me@out.example", "unowned@out.example", "missing@out.example"]}}
        domain = dbm.Domain(user_id=uid, name="out.example")
        db.add(domain)
        db.flush()
        for prefix in ("me", "hidden", "unowned"):
            db.add(dbm.Mailbox(domain_id=domain.id, owner_id=None if prefix == "unowned" else uid,
                               name=prefix, prefix=prefix, address=f"{prefix}@out.example"))
        db.commit()
    app = FastAPI()
    auth.register_auth_middleware_and_routes(app)
    app.router.routes.append(Route("/mcp", endpoint=fx.main.mcp_asgi_app))
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as web:
        web.cookies.set(auth.COOKIE_NAME, browser.cookies.get(auth.COOKIE_NAME))
        yield web, uid, smtp


def _tools(web, token):
    listing = rpc._rpc_post(web, token, "tools/list").json()["result"]["tools"]
    return {t["name"]: t["annotations"] for t in listing}


@pytest.mark.parametrize("gemini", [
    (GEMINI, False), (CALLBACK, True), (GEMINI.replace("redirect.", "redirect-sandbox."), True),
], indirect=True)
def test_send_requires_site_opt_in_and_production_callback(gemini):
    web, _, smtp = gemini
    client = register(web)
    page = web.get("/oauth/authorize", params={**params(client), "send": "1"})
    assert 'name="send"' not in page.text
    assert decide(web, ticket(web, client), send=True).status_code == 403
    assert "send_mail" not in _tools(web, issue(web, client)["access_token"])
    smtp.assert_not_called()


def test_send_is_per_grant_and_confined_to_oauth(gemini):
    web, uid, smtp = gemini
    assert web.get("/api/auth/me").json()["gemini_send_available"] is True
    client = register(web)
    page = web.get("/oauth/authorize", params={**params(client), "send": "1"})
    assert 'name="send"' in page.text and "checked" not in page.text
    assert decide(web, ticket(web, client), origin="https://other.example", send=True).status_code == 403
    readonly = issue(web, client)
    pair = issue(web, client, send=True)
    with dbm.SessionLocal() as db:
        api_key = db.get(dbm.User, uid).api_key
    for key in (readonly["access_token"], api_key):
        assert "send_mail" not in _tools(web, key)
        assert rpc._tool_error_text(rpc._call_mcp_tool(web, key, "send_mail", MESSAGE))
    access = pair["access_token"]
    tools = _tools(web, access)
    assert set(tools) == oauth.READ_TOOLS | {"send_mail"}
    ann = tools["send_mail"]
    assert ann["readOnlyHint"] is False and ann["idempotentHint"] is False
    assert ann["destructiveHint"] is True and ann["openWorldHint"] is True
    assert rpc._tool_error_text(rpc._call_mcp_tool(web, access, "create_draft", MESSAGE))
    with TestClient(web.app, base_url=ORIGIN, follow_redirects=False) as agent:
        assert agent.post("/api/agent/send", json=MESSAGE, headers=rpc._mcp_headers(access)).status_code == 401
    assert auth.get_agent_policy(uid)["allow_send"] is False
    for issued, allowed in ((pair, True), (readonly, False)):
        form = dict(**client, grant_type="refresh_token", refresh_token=issued["refresh_token"])
        refreshed = web.post("/oauth/token", data=form).json()["access_token"]
        assert ("send_mail" in _tools(web, refreshed)) is allowed
    smtp.assert_not_called()


@pytest.mark.parametrize("cap", ["can_send", "allow_agent_send"])
def test_send_rechecks_live_policy(gemini, cap):
    web, uid, smtp = gemini
    client = register(web)
    token = issue(web, client, send=True)["access_token"]
    nonce = ticket(web, client)
    with dbm.SessionLocal() as db:
        user = db.get(dbm.User, uid)
        settings = user.settings
        user.settings = {**settings, "admin_cap": {**settings["admin_cap"], cap: False}}
        db.commit()
    assert decide(web, nonce, send=True).status_code == 403
    assert web.get("/api/auth/me").json()["gemini_send_available"] is False
    assert 'name="send"' not in web.get("/oauth/authorize", params=params(client)).text
    assert "send_mail" not in _tools(web, token)
    assert "not permitted" in rpc._tool_error_text(rpc._call_mcp_tool(web, token, "send_mail", MESSAGE))
    smtp.assert_not_called()


def test_send_validates_sender_and_single_message(gemini):
    web, uid, smtp = gemini
    token = issue(web, register(web), send=True)["access_token"]
    for change in (
        {"from_address": "me"}, {"from_address": "hidden@out.example"},
        {"from_address": "unowned@out.example"}, {"from_address": "missing@out.example"},
        {"to": "a@example.org,b@example.org"}, {"to": "a@example.org\r\nBcc: b@example.org"},
        {"to": "reader@example.org <other@example.org>"}, {"to": "root@localhost"},
        {"to": "user@example.org."}, {"subject": "line\nbreak"},
        {"subject": "x" * 256}, {"text": " "}, {"text": "a\u202eb"},
        {"cc": "another@example.org"}, {"html": "<p>extra</p>"}, {"attachments": []},
    ):
        assert rpc._tool_error_text(rpc._call_mcp_tool(web, token, "send_mail", {**MESSAGE, **change}))
    with dbm.SessionLocal() as db:
        assert not db.query(dbm.Mailbox).filter_by(address="missing@out.example").first()
    smtp.assert_not_called()


def test_mcp_no_local_fallback_for_incomplete_external_or_expired_sender(gemini):
    from datetime import datetime
    web, _, smtp = gemini
    token = issue(web, register(web), send=True)["access_token"]
    with dbm.SessionLocal() as db:
        mailbox = db.query(dbm.Mailbox).filter_by(address=MESSAGE["from_address"]).one()
        mailbox.is_external = True
        db.commit()
        err = rpc._tool_error_text(rpc._call_mcp_tool(web, token, "send_mail", MESSAGE))
        assert "SMTP" in err
        mailbox.smtp_host = "smtp.example.org"
        mailbox.auth_password = dbm.SECRET_PREFIX + "corrupted"
        db.commit()
        err = rpc._tool_error_text(rpc._call_mcp_tool(web, token, "send_mail", MESSAGE))
        assert "SMTP" in err
        assert db.query(dbm.McpSendAttempt).count() == 0
        mailbox.is_external = False
        mailbox.is_temp = True
        mailbox.expires_at = datetime(2020, 1, 1)
        db.commit()
        err = rpc._tool_error_text(rpc._call_mcp_tool(web, token, "send_mail", MESSAGE))
        assert "not permitted" in err
    smtp.assert_not_called()


def test_mcp_send_and_concurrent_duplicate(gemini):
    import mcp_server
    from pathlib import Path
    web, uid, smtp = gemini
    token = issue(web, register(web), send=True)["access_token"]
    smtp.assert_not_called()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda n: rpc._call_mcp_tool(web, token, "send_mail", MESSAGE, n), [51, 52]))
    success, blocked = sorted(results, key=lambda r: bool(r.get("isError")))
    assert "Duplicate" in rpc._tool_error_text(blocked)
    result = rpc._tool_payload(success)
    send = smtp.return_value.__enter__.return_value.send_message
    send.assert_called_once()
    assert send.call_args.kwargs == {"from_addr": MESSAGE["from_address"], "to_addrs": [MESSAGE["to"]]}
    assert send.call_args.args[0].get_body(("plain",)).get_content().strip() == MESSAGE["text"]
    with dbm.SessionLocal() as db:
        sent = db.get(dbm.Mail, result["mail_id"])
        assert sent.folder == "sent" and sent.subject == MESSAGE["subject"]
        assert sent.mailbox.owner_id == uid and sent.body_text == MESSAGE["text"]
    audit = Path(mcp_server.get_audit_log_path()).read_text(encoding="utf-8")
    lines = [line for line in audit.splitlines() if '"action":"send_mail"' in line]
    assert any('"status":"ok"' in line and '"transport":"mcp_oauth"' in line for line in lines)
    for secret in (MESSAGE["text"], MESSAGE["to"], MESSAGE["subject"], token):
        assert secret not in "".join(lines)
    assert web.post(oauth.REVOKE_ALL_PATH, headers=fx.CSRF_HEADERS).status_code == 200
    assert rpc._rpc_post(web, token, "tools/call", {"name": "send_mail", "arguments": MESSAGE}).status_code == 401
    send.assert_called_once()


def test_identical_send_allowed_after_30_seconds(gemini, monkeypatch):
    import mcp_server
    web, _, smtp = gemini
    token = issue(web, register(web), send=True)["access_token"]
    clock = MagicMock(wraps=time)
    monkeypatch.setattr(mcp_server, "time", clock)
    start = int(time.time()) + 0.75
    clock.time.return_value = start
    message = {**MESSAGE, "text": "Duplicate window test"}
    send = smtp.return_value.__enter__.return_value.send_message
    first = rpc._tool_payload(rpc._call_mcp_tool(web, token, "send_mail", message))
    other = {**message, "subject": "Another topic"}
    assert rpc._tool_payload(rpc._call_mcp_tool(web, token, "send_mail", other))["status"] == "submitted"
    for offset in (29, 29.999):
        clock.time.return_value = start + offset
        blocked = rpc._call_mcp_tool(web, token, "send_mail", message)
        assert "30 seconds" in rpc._tool_error_text(blocked)
    assert send.call_count == 2
    clock.time.return_value = start + 30
    second = rpc._tool_payload(rpc._call_mcp_tool(web, token, "send_mail", message))
    assert second["mail_id"] != first["mail_id"] and send.call_count == 3


def test_send_smtp_error_does_not_report_success_or_retry(gemini, monkeypatch):
    web, _, smtp = gemini
    token = issue(web, register(web), send=True)["access_token"]
    monkeypatch.setenv("PRISM_DEV_ALLOW_LOCAL_SAVE", "1")
    smtp.side_effect = OSError("private diagnostic")
    payload = {**MESSAGE, "text": "A different message"}
    error = rpc._tool_error_text(rpc._call_mcp_tool(web, token, "send_mail", payload))
    assert "not confirmed" in error and "private diagnostic" not in error
    assert "Duplicate" in rpc._tool_error_text(rpc._call_mcp_tool(web, token, "send_mail", payload))
    smtp.assert_called_once()


def test_existing_oauth_grants_migrate_as_read_only():
    from sqlalchemy import create_engine, text
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE mcp_oauth_grants (id INTEGER PRIMARY KEY)"))
        conn.execute(text("INSERT INTO mcp_oauth_grants (id) VALUES (1)"))
    dbm.run_migrations_on_engine(engine)
    dbm.run_migrations_on_engine(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT allow_gemini_send FROM mcp_oauth_grants")).scalar_one() == 0


def test_refresh_revocation_and_account_controls(site):
    web, uid = site
    client = register(web)
    pair = issue(web, client)
    form = dict(**client, grant_type="refresh_token", refresh_token=pair["refresh_token"])
    assert web.post("/oauth/token", data={**form, "resource": ORIGIN}).status_code == 400
    assert web.post("/oauth/token", data={**form, **register(web)}).status_code == 400
    assert web.post("/oauth/token", data={**form, "scope": "write"}).status_code == 400
    new = web.post("/oauth/token", data=form).json()
    assert new["refresh_token"] == pair["refresh_token"]
    assert new["access_token"] != pair["access_token"]
    assert rpc._rpc_post(web, pair["access_token"], "tools/list").status_code == 401
    assert rpc._rpc_post(web, new["access_token"], "tools/list").status_code == 200
    assert web.post("/oauth/revoke", data={**client, "token": new["refresh_token"]}).status_code == 200
    assert rpc._rpc_post(web, new["access_token"], "tools/list").status_code == 401
    assert web.post("/oauth/token", data=form).status_code == 400
    other = issue(web, client)
    assert web.post(oauth.REVOKE_ALL_PATH).status_code == 403
    assert web.post(oauth.REVOKE_ALL_PATH, headers=fx.CSRF_HEADERS).status_code == 200
    assert rpc._rpc_post(web, other["access_token"], "tools/list").status_code == 401


def test_expiry_disable_and_rotation(site):
    web, uid = site
    client = register(web)
    pair = issue(web, client)
    form = dict(**client, grant_type="refresh_token", refresh_token=pair["refresh_token"])
    with dbm.SessionLocal() as db:
        grant = db.query(oauth.Grant).filter_by(user_id=uid).one()
        grant.access_expires_at = int(time.time()) - 1
        db.commit()
        assert rpc._rpc_post(web, pair["access_token"], "tools/list").status_code == 401
        user = db.get(dbm.User, uid)
        user.is_active = False
        db.commit()
        assert web.post("/oauth/token", data=form).status_code == 400
        user.is_active = True
        user.api_key = auth.generate_api_key()
        db.commit()
        assert web.post("/oauth/token", data=form).status_code == 400


@pytest.mark.parametrize("connector_id, public_origin", [
    ("123456-mail_example_com", ORIGIN),
    ("1a2b3c4d5e6f7890abcdef01", ORIGIN),
    ("abcde0123456789abcdef012", ORIGIN + ":443"),
])
def test_gemini_six_callbacks_and_long_state(site, monkeypatch, connector_id, public_origin):
    _, uid = site
    monkeypatch.delenv("PRISM_MCP_OAUTH_REDIRECT_URIS")
    monkeypatch.setenv("PRISM_MCP_OAUTH_GEMINI", "1")
    monkeypatch.setenv("PRISM_PUBLIC_ORIGIN", public_origin)
    app = FastAPI(lifespan=fx.main._app_lifespan)
    auth.register_auth_middleware_and_routes(app)
    app.router.routes.append(Route("/mcp", endpoint=fx.main.mcp_asgi_app))
    callbacks = [
        f"https://oauth-redirect{suffix}.googleusercontent.com/{path}/user_bound_custom-mcp-{connector_id}"
        for suffix in ("", "-test", "-sandbox") for path in ("r", "a")
    ]
    password = secrets.token_urlsafe(24)
    with dbm.SessionLocal() as db:
        db.get(dbm.User, uid).password_hash = auth.hash_password(password)
        db.commit()
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as web:
        assert web.get(oauth.RESOURCE_METADATA + "/mcp").json()["resource"] == RESOURCE
        for bad in (
            callbacks[0].replace(".com/", ".com.other.example/"),
            callbacks[0].replace("/r/", "/other/"),
            callbacks[0].replace("https://", "http://"), callbacks[0] + "#fragment",
            callbacks[0] + "?next=elsewhere", callbacks[0] + "/../other", CALLBACK,
        ):
            rejected = web.post("/oauth/register", json={"redirect_uris": callbacks + [bad]})
            assert rejected.status_code == 400 and rejected.json()["error"] == "invalid_redirect_uri"
        result = web.post("/oauth/register", json={
            "client_name": "Google", "redirect_uris": callbacks, "response_types": ["code"],
            "grant_types": ["authorization_code", "refresh_token"], "token_endpoint_auth_method": "client_secret_post",
        })
        assert result.status_code == 201, result.text
        assert result.json()["redirect_uris"] == callbacks
        client = {k: result.json()[k] for k in ("client_id", "client_secret")}
        query = {**params(client), "redirect_uri": callbacks[0], "state": "z" * 2048 + "/+=&"}
        query.pop("scope")
        query.pop("resource")
        start = web.get("/oauth/authorize", params=query)
        assert start.status_code == 302
        target = parse_qs(urlsplit(start.headers["location"]).query)["next"][0]
        login = web.post("/api/auth/login", headers=fx.CSRF_HEADERS, json={
            "username": "oauth-test", "password": password, "next": target,
        })
        assert login.status_code == 200 and login.json()["redirect"] == target
        # Even a valid Google relay for a different connector is not registered to this client.
        other = callbacks[0].replace(connector_id, "fedcba9876543210fedcba98")
        assert web.get("/oauth/authorize", params={**query, "redirect_uri": other}).status_code == 400
        response = web.get(login.json()["redirect"])
        assert response.status_code == 200
        nonce = re.search(r'name="ticket" value="([^"]+)"', response.text)[1]
        redirect = decide(web, nonce).headers["location"]
        assert redirect.startswith(callbacks[0] + "?")
        fields = parse_qs(urlsplit(redirect).query)
        assert fields["state"] == [query["state"]]
        form = dict(**client, grant_type="authorization_code", code=fields["code"][0],
                    code_verifier=VERIFIER, redirect_uri=callbacks[0])
        assert web.post("/oauth/token", data={**form, "redirect_uri": callbacks[1]}).status_code == 400
        issued = web.post("/oauth/token", data=form)
        assert issued.status_code == 200
        token = issued.json()["access_token"]
        web.cookies.clear()
        init = rpc._rpc_post(web, token, "initialize", {
            "protocolVersion": "2025-11-25", "capabilities": {},
            "clientInfo": {"name": "test-connector", "version": "1"},
        })
        assert init.status_code == 200, init.text
        assert init.json()["result"]["protocolVersion"] == "2025-11-25"
        listed = rpc._rpc_post(web, token, "tools/list", {}, extra_headers={
            "Origin": ORIGIN, "MCP-Protocol-Version": "2025-11-25",
        })
        assert listed.status_code == 200, listed.text
        assert {t["name"] for t in listed.json()["result"]["tools"]} == oauth.READ_TOOLS
        assert rpc._tool_payload(rpc._call_mcp_tool(web, token, "list_mailboxes"))["total"] == 0


def test_gemini_hex_callback_requires_opt_in_and_exact_format(site, monkeypatch):
    prefix = "https://oauth-redirect.googleusercontent.com/r/user_bound_custom-mcp-"
    connector_id = "abcdef0123456789abcdef01"
    assert not oauth.configured_server().accepts(prefix + connector_id)
    monkeypatch.setenv("PRISM_MCP_OAUTH_GEMINI", "1")
    server = oauth.configured_server()
    assert server.accepts(prefix + connector_id)
    for bad in (connector_id[:-1], connector_id + "0", connector_id[:-1] + "g",
                connector_id.upper(), connector_id + "-extra"):
        assert not server.accepts(prefix + bad)


def test_registration_limits_and_unauthenticated_discovery(site):
    web, _ = site
    web.cookies.clear()
    assert web.head("/mcp").status_code == 401
    assert web.get(oauth.RESOURCE_METADATA + "/mcp").status_code == 200
    assert web.get(oauth.SERVER_METADATA).status_code == 200
    assert web.post("/oauth/register", content=b"X" * 20000).status_code == 413
    for _ in range(oauth.MAX_REGISTER_ATTEMPTS):
        web.post("/oauth/register", json={})
    assert web.post("/oauth/register", json={"redirect_uris": [CALLBACK]}).status_code == 429


def test_parallel_redeem_only_once(site):
    web, _ = site
    form = code_form(web, register(web))
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(lambda _: web.post("/oauth/token", data=form).status_code, range(2)))
    assert sorted(codes) == [200, 400]


def test_live_mailbox_policy_and_owner_isolation(site):
    web, uid = site
    token = issue(web, register(web))["access_token"]
    with dbm.SessionLocal() as db:
        domain = dbm.Domain(user_id=uid, name="oauth-test.example")
        db.add(domain)
        db.flush()
        ids = []
        for name in ("one", "two", "other"):
            address = f"{name}@oauth-test.example"
            mailbox = dbm.Mailbox(domain_id=domain.id, owner_id=uid if name != "other" else None,
                                  name=name, prefix=name, address=address)
            db.add(mailbox)
            db.flush()
            msg = dbm.Mail(mailbox_id=mailbox.id, sender="test@example.org", recipient=address,
                           subject=name, body_text="sample message")
            db.add(msg)
            db.flush()
            ids.append(msg.id)
        db.commit()
        result = rpc._tool_payload(rpc._call_mcp_tool(web, token, "list_mailboxes"))
        assert result["total"] == 2
        user = db.get(dbm.User, uid)
        user.settings = {"agent_policy": {"allowed_addresses": ["one@oauth-test.example"], "allow_sync": True}}
        db.commit()
        result = rpc._tool_payload(rpc._call_mcp_tool(web, token, "search_mails", {"sync_external": True}))
        assert result["sync_state"] == "sync_disabled"
        assert [item["id"] for item in result["items"]] == [ids[0]]
        assert rpc._tool_payload(rpc._call_mcp_tool(web, token, "read_mail", {"mail_id": ids[0]}))["id"] == ids[0]
        for mid in ids[1:]:
            result = rpc._call_mcp_tool(web, token, "read_mail", {"mail_id": mid})
            assert "MAIL_NOT_FOUND" in rpc._tool_error_text(result)
        assert not db.get(dbm.Mail, ids[0]).is_read


def test_issue_rejects_expired_client_boundary(site, monkeypatch):
    web, _ = site
    client = register(web)
    form = code_form(web, client)
    now = int(time.time())
    server = oauth.configured_server()
    info = server._client(client["client_id"])
    info.client_secret_expires_at = now
    monkeypatch.setattr(oauth.time, "time", lambda: now)
    assert server._issue(info, form["code"]) is None
    with dbm.SessionLocal() as db:
        row = db.query(oauth.Grant).filter_by(client_id=client["client_id"]).one()
        assert row.code_hash is not None and row.access_hash is None


def test_registration_respects_max_clients_cap(site, monkeypatch):
    web, _ = site
    monkeypatch.setattr(oauth, "MAX_CLIENTS", 1)
    first = register(web)
    # Fresh ungranted client within grace window is protected
    blocked = web.post("/oauth/register", json={
        "redirect_uris": [CALLBACK], "token_endpoint_auth_method": "client_secret_post",
    })
    assert blocked.status_code == 400
    assert blocked.json()["error"] == "invalid_client_metadata"
    # Idle ungranted client past grace window is evicted (prevents 90d pool exhaustion DoS)
    with dbm.SessionLocal() as db:
        row = db.get(oauth.Client, first["client_id"])
        row.expires_at = int(time.time()) + oauth.CLIENT_TTL - oauth.IDLE_CLIENT_GRACE - 10
        db.commit()
    second = register(web)
    assert second["client_id"] != first["client_id"]
    with dbm.SessionLocal() as db:
        assert db.get(oauth.Client, first["client_id"]) is None
    # Active client with a live Grant is NOT evicted even past grace window
    issue(web, second)
    with dbm.SessionLocal() as db:
        row = db.get(oauth.Client, second["client_id"])
        row.expires_at = int(time.time()) + oauth.CLIENT_TTL - oauth.IDLE_CLIENT_GRACE - 10
        db.commit()
    still_blocked = web.post("/oauth/register", json={
        "redirect_uris": [CALLBACK], "token_endpoint_auth_method": "client_secret_post",
    })
    assert still_blocked.status_code == 400
    # Once actually expired, new registration succeeds
    with dbm.SessionLocal() as db:
        row = db.get(oauth.Client, second["client_id"])
        row.expires_at = int(time.time()) - 1
        db.commit()
    assert register(web)["client_id"] != second["client_id"]


def test_cors_middleware_excludes_oauth_and_well_known():
    third_party = "https://cors.example.org"
    app = FastAPI()

    @app.get("/oauth/authorize")
    def _auth():
        return {"ok": True}

    @app.get("/.well-known/oauth-authorization-server")
    def _meta():
        return {"ok": True}

    @app.get("/api/ping")
    def _ping():
        return {"ok": True}

    app.add_middleware(
        fx.main._NonMcpCORSMiddleware,
        allow_origins=[third_party],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    with TestClient(app) as client:
        for path in ("/oauth/authorize", "/.well-known/oauth-authorization-server"):
            res = client.get(path, headers={"Origin": third_party})
            assert res.status_code == 200
            assert "access-control-allow-origin" not in res.headers
            assert "access-control-allow-credentials" not in res.headers
        api_res = client.get("/api/ping", headers={"Origin": third_party})
        assert api_res.headers.get("access-control-allow-origin") == third_party


def test_sliding_client_renewal_on_authorize_and_refresh(site):
    web, _ = site
    client = register(web)
    old_exp = int(time.time()) + 5 * 86400
    with dbm.SessionLocal() as db:
        row = db.get(oauth.Client, client["client_id"])
        row.expires_at = old_exp
        db.commit()
    pair = issue(web, client)
    server = oauth.configured_server()
    refreshed_info = server._client(client["client_id"])
    assert refreshed_info.client_secret_expires_at > old_exp + 30 * 86400
    # Also slide on refresh_token
    older_exp = int(time.time()) + 10 * 86400
    with dbm.SessionLocal() as db:
        row = db.get(oauth.Client, client["client_id"])
        row.expires_at = older_exp
        db.commit()
    r = web.post("/oauth/token", data=dict(**client, grant_type="refresh_token", refresh_token=pair["refresh_token"]))
    assert r.status_code == 200, r.text
    assert server._client(client["client_id"]).client_secret_expires_at > older_exp + 30 * 86400


def test_default_443_port_and_unknown_well_known_404(site, monkeypatch):
    web, _ = site
    web.cookies.clear()
    assert web.get(oauth.SERVER_METADATA, headers={"Host": "mail.example.com:443"}).status_code == 200
    for unknown in ("/.well-known/openid-configuration", "/.well-known/oauth-protected-resource/mcp/"):
        r = web.get(unknown)
        assert r.status_code == 404 and r.json()["error"] == "not_found"
    monkeypatch.setenv("PRISM_PUBLIC_ORIGIN", "https://mail.example.com:443")
    srv = oauth.configured_server()
    assert srv.issuer == "https://mail.example.com" and srv.host == "mail.example.com"


@pytest.mark.parametrize("edition,light,dark,detail", [
    ("v2", "#efefe9", "#08080a", "--prism-dot:#60A5FA"),
    ("apple", "#eef1f8", "#121318", "--wordmark-start:#f2f4f8"),
    ("editorial", "#F5F2EB", "#141311", "--vermilion:#E05A3F"),
    ("decode", "#eaecef", "#101113", "--signal:#1a8bff"),
])
@pytest.mark.parametrize("mode", ["light", "dark", "system"])
def test_account_and_consent_share_member_appearance(site, edition, light, dark, detail, mode):
    web, uid = site
    with dbm.SessionLocal() as db:
        user = db.get(dbm.User, uid)
        user.settings = {"ui_edition": edition, "color_mode": mode,
                         "ui_variants": {"color_mode": "dark"}}
        db.commit()
    account = web.get("/account")
    consent = web.get("/oauth/authorize", params=params(register(web)))
    mark = getattr(wordmark_assets, f"WORDMARK_{edition.upper()}_SVG")
    for page in (account, consent):
        assert page.status_code == 200
        assert page.headers["cache-control"] == "no-store"
        assert f'data-edition="{edition}" data-theme="{mode}"' in page.text
        assert f"--bg:{light}" in page.text and f"--bg:{dark}" in page.text
        assert "prefers-color-scheme:dark" in page.text
        assert detail in page.text
        assert mark.replace(' xmlns="http://www.w3.org/2000/svg"', "") in page.text
        assert "__WORDMARK__" not in page.text
    assert 'href="#mcp"' in account.text and 'data-view="mcp"' in account.text
    assert account.text.count('id="oauthBlock"') == 1
    assert "<script" not in consent.text and 'name="send"' not in consent.text
    assert "default-src 'none'" in consent.headers["content-security-policy"]


def test_portal_uses_legacy_mode_and_discards_unknown_theme_strings(site):
    web, uid = site
    client = register(web)
    for saved, expected in [("light", "light"), ('"><bad-mode>', "system")]:
        with dbm.SessionLocal() as db:
            user = db.get(dbm.User, uid)
            user.settings = {"ui_edition": '"><bad-edition>', "ui_variants": {"color_mode": saved}}
            db.commit()
        for page in (web.get("/account"), web.get("/oauth/authorize", params=params(client))):
            assert f'data-edition="v2" data-theme="{expected}"' in page.text
            assert "<bad-" not in page.text


def test_consent_theme_and_oauth_audit_log(site):
    import json
    import mcp_server
    web, uid = site
    with dbm.SessionLocal() as db:
        user = db.get(dbm.User, uid)
        user.settings = {"color_mode": "dark"}
        db.commit()
    client = register(web)
    consent = web.get("/oauth/authorize", params=params(client))
    assert consent.status_code == 200
    assert 'data-theme="dark"' in consent.text
    assert 'form-action' not in consent.headers.get("content-security-policy", "")
    token = issue(web, client)["access_token"]
    audit_path = mcp_server.get_audit_log_path()
    before = open(audit_path, encoding="utf-8").read().splitlines() if __import__("os").path.exists(audit_path) else []
    assert rpc._tool_payload(rpc._call_mcp_tool(web, token, "list_mailboxes"))["total"] == 0
    blocked = rpc._call_mcp_tool(web, token, "create_draft")
    assert "read-only" in rpc._tool_error_text(blocked)
    after = [json.loads(ln) for ln in open(audit_path, encoding="utf-8").read().splitlines()[len(before):] if ln.strip()]
    assert any(e["action"] == "list_mailboxes" and e["transport"] == "mcp_oauth" and e["policy_decision"] == "allow" for e in after)
    assert any(e["action"] == "create_draft" and e["transport"] == "mcp_oauth" and e["policy_decision"] == "deny" and e["error_code"] == "OAUTH_READ_ONLY" for e in after)


