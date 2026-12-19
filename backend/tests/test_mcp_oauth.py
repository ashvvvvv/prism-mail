"""Exercise the real auth middleware and Streamable HTTP, without external services."""
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import re
import secrets
import time
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from starlette.routing import Route

import test_mcp_and_hardening as rpc
import test_security_and_api as fx
import mcp_oauth as oauth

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


def decide(web, nonce, decision="allow", origin=ORIGIN):
    return web.post("/oauth/decision", data=dict(ticket=nonce, decision=decision),
                    headers={"Origin": origin})


def code_form(web, client):
    nonce = ticket(web, client)
    response = decide(web, nonce)
    assert response.status_code == 303
    assert response.headers["location"].startswith(CALLBACK + "?")
    result = parse_qs(urlsplit(response.headers["location"]).query)
    assert result["state"] == [params(client)["state"]]
    assert decide(web, nonce).status_code == 403
    return dict(**client, grant_type="authorization_code", code=result["code"][0],
                redirect_uri=CALLBACK, code_verifier=VERIFIER, resource=RESOURCE)


def issue(web, client):
    response = web.post("/oauth/token", data=code_form(web, client))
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
        for name in ("create_mailbox", "create_draft", "triage_mails", "wait_for_code", "read_attachment"):
            result = rpc._call_mcp_tool(agent, token, name)
            assert "read-only" in rpc._tool_error_text(result)
        assert agent.get("/api/auth/me", headers=rpc._mcp_headers(token)).status_code == 401
        assert agent.get("/api/agent/mails", headers=rpc._mcp_headers(token)).status_code == 401
        assert agent.get("/mcp", headers={"X-API-Key": token}).status_code == 401
        legacy_tools = rpc._rpc_post(agent, api_key, "tools/list", {}).json()["result"]["tools"]
        assert "create_draft" in {t["name"] for t in legacy_tools}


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


