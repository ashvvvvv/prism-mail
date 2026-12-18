"""Comprehensive multi-user isolation, temporary mailbox TTL/history, prefix-mode,
admin RBAC, external-mailbox isolation, and MCP tenant-scoping test suite.
"""

from datetime import datetime, timedelta, timezone
import json
from typing import Any, Dict
from unittest.mock import patch

from fastapi.testclient import TestClient

import test_security_and_api as fixtures

main = fixtures.main
database = fixtures.database
auth_portal = fixtures.auth_portal
multi_user = __import__("multi_user")

CSRF = {"X-Requested-With": "PrismMail"}
MU_DOMAIN_A = "mushare-a.example"
MU_DOMAIN_B = "mushare-b.example"


def _login_as(username: str, password: str) -> TestClient:
    client = TestClient(main.app)
    r = client.post(
        "/api/auth/login",
        headers=CSRF,
        json={"username": username, "password": password, "remember": True},
    )
    assert r.status_code == 200, f"login failed for {username}: {r.status_code} {r.text}"
    return client


def _admin_client() -> TestClient:
    with database.SessionLocal() as db:
        adm = auth_portal.get_primary_admin(db)
        assert adm is not None
        uname = adm.username
    return _login_as(uname, fixtures._current_password())


def _mcp_call(client: TestClient, api_key: str, method: str, params: Dict[str, Any] | None = None, req_id: int = 1):
    body: Dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
    if params is not None:
        body["params"] = params
    r = client.post(
        "/mcp",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        },
        json=body,
    )
    return r


def _ensure_domains(admin_c: TestClient) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for dname in (MU_DOMAIN_A, MU_DOMAIN_B):
        with database.SessionLocal() as db:
            d = db.query(database.Domain).filter_by(name=dname).first()
            if d:
                out[dname] = d.id
                continue
        r = admin_c.post("/api/domains", headers=CSRF, json={"name": dname, "description": dname})
        assert r.status_code == 200, r.text
        out[dname] = r.json()["id"]
    return out


def _reset_mu_users(admin_c: TestClient) -> None:
    multi_user.reset_temp_rate_limiter()
    with database.SessionLocal() as db:
        for uname in ("mu_alice", "mu_bob", "mu_disabled"):
            u = db.query(database.User).filter_by(username=uname).first()
            if u:
                r = admin_c.delete(f"/api/admin/users/{u.id}?reassign_to_admin=false", headers=CSRF)
                assert r.status_code == 200, r.text
        db.query(database.MailboxHistory).filter(
            database.MailboxHistory.domain_name.in_([MU_DOMAIN_A, MU_DOMAIN_B])
        ).delete(synchronize_session=False)
        db.commit()


def test_admin_creates_members_and_enforces_rbac_and_cap_ceiling():
    with TestClient(main.app):
        admin_c = _admin_client()
        doms = _ensure_domains(admin_c)
        _reset_mu_users(admin_c)

        # Create Alice with random_only grant on MU_DOMAIN_A
        r = admin_c.post(
            "/api/admin/users",
            headers=CSRF,
            json={
                "username": "mu_alice",
                "display_name": "Alice",
                "password": "AliceStrongPassword#1",
                "admin_cap": {
                    "can_send": True,
                    "can_add_external": True,
                    "allow_temp_provision": True,
                    "allow_agent_send": False,
                    "temp_quota": 3,
                    "temp_rate_per_hour": 5,
                    "default_temp_ttl_hours": 24,
                    "max_temp_ttl_hours": 72,
                },
                "temp_grants": [
                    {"domain_id": doms[MU_DOMAIN_A], "allow_temp": True, "prefix_mode": "random_only"}
                ],
            },
        )
        assert r.status_code == 200, r.text
        alice_id = r.json()["user"]["id"]
        assert r.json()["user"]["is_admin"] is False

        alice_c = _login_as("mu_alice", "AliceStrongPassword#1")

        # Alice cannot access any admin or domain-management endpoint
        for method, path, body in [
            ("GET", "/api/admin/overview", None),
            ("GET", "/api/admin/users", None),
            ("POST", "/api/admin/users", {"username": "hacker"}),
            ("POST", "/api/domains", {"name": "evil.example"}),
            ("DELETE", f"/api/domains/{doms[MU_DOMAIN_A]}", None),
            ("POST", f"/api/domains/{doms[MU_DOMAIN_A]}/mailboxes", {"prefix": "vip"}),
        ]:
            resp = getattr(alice_c, method.lower())(path, headers=CSRF, json=body) if body is not None else getattr(alice_c, method.lower())(path, headers=CSRF)
            assert resp.status_code == 403, f"{method} {path} returned {resp.status_code}: {resp.text}"

        # Alice sees only MU_DOMAIN_A (granted), NOT MU_DOMAIN_B, and NO dns_records
        rd = alice_c.get("/api/domains", headers=CSRF)
        assert rd.status_code == 200
        dnames = [d["name"] for d in rd.json()]
        assert MU_DOMAIN_A in dnames
        assert MU_DOMAIN_B not in dnames
        for d in rd.json():
            assert "dns_records" not in d

        # Alice cannot self-escalate admin_cap via PATCH /api/user/settings
        rs = alice_c.patch(
            "/api/user/settings",
            headers=CSRF,
            json={
                "settings": {
                    "admin_cap": {"can_send": True, "allow_agent_send": True, "temp_quota": 999},
                    "agent_policy": {"allow_send": True, "allow_provision": True},
                }
            },
        )
        assert rs.status_code == 200
        eff = rs.json()["effective_agent_policy"]
        assert eff["allow_send"] is False  # clamped by admin_cap.allow_agent_send=False
        assert eff["allow_provision"] is True
        me = alice_c.get("/api/auth/me", headers=CSRF).json()
        assert me["admin_cap"]["temp_quota"] == 3
        assert me["admin_cap"]["allow_agent_send"] is False

        # Disable Alice -> immediately invalidates session and Bearer API key
        with database.SessionLocal() as db:
            alice_key = db.query(database.User).filter_by(id=alice_id).first().api_key
        assert _mcp_call(admin_c, alice_key, "initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}).status_code == 200

        r_dis = admin_c.patch(f"/api/admin/users/{alice_id}", headers=CSRF, json={"is_active": False})
        assert r_dis.status_code == 200
        assert alice_c.get("/api/auth/me", headers=CSRF).status_code == 401
        assert _mcp_call(admin_c, alice_key, "tools/list", {}).status_code == 401
        r_relogin = TestClient(main.app).post(
            "/api/auth/login",
            headers=CSRF,
            json={"username": "mu_alice", "password": "AliceStrongPassword#1"},
        )
        assert r_relogin.status_code == 403


def test_cross_user_isolation_web_rest_and_mcp():
    with TestClient(main.app) as root_c:
        admin_c = _admin_client()
        doms = _ensure_domains(admin_c)
        _reset_mu_users(admin_c)

        ra = admin_c.post(
            "/api/admin/users",
            headers=CSRF,
            json={"username": "mu_alice", "password": "AliceStrongPassword#1", "temp_grants": [{"domain_id": doms[MU_DOMAIN_A], "allow_temp": True, "prefix_mode": "random_only"}]},
        )
        rb = admin_c.post(
            "/api/admin/users",
            headers=CSRF,
            json={"username": "mu_bob", "password": "BobStrongPassword#1", "admin_cap": {"can_send": False, "can_add_external": False}},
        )
        assert ra.status_code == 200 and rb.status_code == 200
        alice_id = ra.json()["user"]["id"]
        bob_id = rb.json()["user"]["id"]

        # Admin assigns permanent mailboxes
        ma = admin_c.post("/api/admin/mailboxes", headers=CSRF, json={"domain_id": doms[MU_DOMAIN_A], "prefix": "aliceperm", "owner_id": alice_id, "name": "Alice Perm"})
        mb = admin_c.post("/api/admin/mailboxes", headers=CSRF, json={"domain_id": doms[MU_DOMAIN_B], "prefix": "bobperm", "owner_id": bob_id, "name": "Bob Perm"})
        assert ma.status_code == 200 and mb.status_code == 200
        alice_mb_id = ma.json()["id"]
        bob_mb_id = mb.json()["id"]

        # Seed secret mail for Alice, Bob, and Admin
        with database.SessionLocal() as db:
            adm_user = auth_portal.get_primary_admin(db)
            adm_mb = db.query(database.Mailbox).filter(database.Mailbox.address == f"admin@{MU_DOMAIN_A}").first()
            alice_mail = database.Mail(mailbox_id=alice_mb_id, folder="inbox", sender="s@x.test", recipient=f"aliceperm@{MU_DOMAIN_A}", subject="Alice Secret OTP 111222", body_text="code 111222")
            bob_mail = database.Mail(mailbox_id=bob_mb_id, folder="inbox", sender="s@x.test", recipient=f"bobperm@{MU_DOMAIN_B}", subject="Bob Secret OTP 999888", body_text="code 999888")
            adm_mail = database.Mail(mailbox_id=adm_mb.id, folder="inbox", sender="s@x.test", recipient=adm_mb.address, subject="Admin Secret OTP 777666", body_text="code 777666")
            db.add_all([alice_mail, bob_mail, adm_mail])
            db.commit()
            alice_mail_id, bob_mail_id, adm_mail_id = alice_mail.id, bob_mail.id, adm_mail.id
            alice_key = db.query(database.User).filter_by(id=alice_id).first().api_key
            bob_key = db.query(database.User).filter_by(id=bob_id).first().api_key
            adm_mb_id = adm_mb.id

        alice_c = _login_as("mu_alice", "AliceStrongPassword#1")
        bob_c = _login_as("mu_bob", "BobStrongPassword#1")

        # Web list_mails isolation (neither Alice nor Bob nor Admin sees the others' mail)
        a_ids = {m["id"] for m in alice_c.get("/api/mails", headers=CSRF).json()["items"]}
        b_ids = {m["id"] for m in bob_c.get("/api/mails", headers=CSRF).json()["items"]}
        adm_ids = {m["id"] for m in admin_c.get("/api/mails", headers=CSRF).json()["items"]}
        assert alice_mail_id in a_ids and bob_mail_id not in a_ids and adm_mail_id not in a_ids
        assert bob_mail_id in b_ids and alice_mail_id not in b_ids and adm_mail_id not in b_ids
        assert adm_mail_id in adm_ids and alice_mail_id not in adm_ids and bob_mail_id not in adm_ids

        # Direct IDOR read/patch/delete/attachments/counts/bulk
        assert alice_c.get(f"/api/mails/{bob_mail_id}", headers=CSRF).status_code == 404
        assert alice_c.get(f"/api/mails/{adm_mail_id}", headers=CSRF).status_code == 404
        assert alice_c.patch(f"/api/mails/{bob_mail_id}", headers=CSRF, json={"is_read": True}).status_code == 404
        assert alice_c.delete(f"/api/mails/{bob_mail_id}?permanent=true", headers=CSRF).status_code == 404
        assert alice_c.get(f"/api/mails/{bob_mail_id}/attachments", headers=CSRF).status_code == 404
        assert alice_c.get(f"/api/mails/{bob_mail_id}/attachments/0", headers=CSRF).status_code == 404
        assert alice_c.get(f"/api/mails/counts?mailbox_id={bob_mb_id}", headers=CSRF).json()["inbox"] == 0

        # Bulk delete by Alice does NOT touch Bob's or Admin's mail
        r_bulk = alice_c.post("/api/mails/bulk-delete", headers=CSRF, json={"folder": "inbox", "mailbox_id": bob_mb_id, "permanent": True})
        assert r_bulk.status_code == 200 and r_bulk.json()["deleted_count"] == 0

        # Send spoofing & can_send enforcement
        assert alice_c.post("/api/mails", headers=CSRF, json={"mailbox_id": bob_mb_id, "recipient": "x@y.test", "subject": "hi"}).status_code == 404
        assert bob_c.post("/api/mails", headers=CSRF, json={"mailbox_id": bob_mb_id, "recipient": "x@y.test", "subject": "hi"}).status_code == 403

        # Permanent local mailbox cannot be deleted by member
        assert alice_c.delete(f"/api/mailboxes/{alice_mb_id}", headers=CSRF).status_code == 403
        # Member cannot delete another user's mailbox
        assert alice_c.delete(f"/api/mailboxes/{bob_mb_id}", headers=CSRF).status_code == 404

        # External mailbox overwrite / cap enforcement
        assert bob_c.post("/api/external-mailboxes/test", headers=CSRF, json={"address": "bob@gmail.com", "auth_password": "abc"}).status_code == 403
        assert bob_c.post("/api/external-mailboxes", headers=CSRF, json={"address": "bob@gmail.com", "auth_password": "abc"}).status_code == 403

        with database.SessionLocal() as db:
            ext_dom = db.query(database.Domain).filter_by(name="extshare.test").first()
            if not ext_dom:
                ext_dom = database.Domain(user_id=alice_id, name="extshare.test", is_external=True, is_verified=True)
                db.add(ext_dom)
                db.commit()
                db.refresh(ext_dom)
            if not db.query(database.Mailbox).filter_by(address="owner@extshare.test").first():
                ext_mb = database.Mailbox(domain_id=ext_dom.id, owner_id=adm_mb_id and auth_portal.get_primary_admin(db).id, prefix="owner", address="owner@extshare.test", name="Admin Ext", is_external=True, provider="custom", imap_host="imap.extshare.test", smtp_host="smtp.extshare.test")
                ext_mb.set_auth_password("supersecret")
                db.add(ext_mb)
                db.commit()

        assert alice_c.post("/api/external-mailboxes/test", headers=CSRF, json={"address": "owner@extshare.test", "auth_password": "", "imap_host": "imap.extshare.test", "smtp_host": "smtp.extshare.test"}).status_code == 409
        assert alice_c.post("/api/external-mailboxes", headers=CSRF, json={"address": "owner@extshare.test", "auth_password": "hack", "imap_host": "imap.extshare.test", "smtp_host": "smtp.extshare.test"}).status_code == 409

        # MCP isolation: Alice's Bearer key cannot see/read/triage/draft Bob's or Admin's mails
        r_mb = _mcp_call(root_c, alice_key, "tools/call", {"name": "list_mailboxes", "arguments": {}})
        assert r_mb.status_code == 200
        mb_payload = json.loads(r_mb.json()["result"]["content"][0]["text"])
        addrs = [m["address"] for m in mb_payload["mailboxes"]]
        assert f"aliceperm@{MU_DOMAIN_A}" in addrs
        assert f"bobperm@{MU_DOMAIN_B}" not in addrs
        assert mb_payload["local_domains"] == [MU_DOMAIN_A]

        r_search = _mcp_call(root_c, alice_key, "tools/call", {"name": "search_mails", "arguments": {"query": "Secret"}})
        sp = json.loads(r_search.json()["result"]["content"][0]["text"])
        assert [i["id"] for i in sp["items"]] == [alice_mail_id]

        r_read_bob = _mcp_call(root_c, alice_key, "tools/call", {"name": "read_mail", "arguments": {"mail_id": bob_mail_id}})
        assert r_read_bob.json()["result"].get("isError") is True
        assert "MAIL_NOT_FOUND" in r_read_bob.json()["result"]["content"][0]["text"]

        r_code_bob = _mcp_call(root_c, alice_key, "tools/call", {"name": "wait_for_code", "arguments": {"address": f"bobperm@{MU_DOMAIN_B}", "wait_seconds": 0}})
        cp = json.loads(r_code_bob.json()["result"]["content"][0]["text"])
        assert cp["status"] == "pending" and cp["verification_code"] is None

        r_triage_bob = _mcp_call(root_c, alice_key, "tools/call", {"name": "triage_mails", "arguments": {"mail_ids": [bob_mail_id], "is_read": True}})
        assert r_triage_bob.json()["result"].get("isError") is True

        r_draft_bob = _mcp_call(root_c, alice_key, "tools/call", {"name": "create_draft", "arguments": {"to": "x@y.test", "subject": "hi", "text": "hi", "from_address": f"bobperm@{MU_DOMAIN_B}"}})
        assert r_draft_bob.json()["result"].get("isError") is True


def test_temp_mailbox_prefix_modes_quota_ttl_history_and_restore():
    with TestClient(main.app) as root_c:
        admin_c = _admin_client()
        doms = _ensure_domains(admin_c)
        _reset_mu_users(admin_c)

        ra = admin_c.post(
            "/api/admin/users",
            headers=CSRF,
            json={
                "username": "mu_alice",
                "password": "AliceStrongPassword#1",
                "admin_cap": {"temp_quota": 2, "temp_rate_per_hour": 10, "default_temp_ttl_hours": 48, "max_temp_ttl_hours": 72},
                "temp_grants": [
                    {"domain_id": doms[MU_DOMAIN_A], "allow_temp": True, "prefix_mode": "random_only"},
                ],
            },
        )
        alice_id = ra.json()["user"]["id"]
        rb = admin_c.post(
            "/api/admin/users",
            headers=CSRF,
            json={
                "username": "mu_bob",
                "password": "BobStrongPassword#1",
                "temp_grants": [
                    {"domain_id": doms[MU_DOMAIN_A], "allow_temp": True, "prefix_mode": "namespaced_custom", "namespace": "bob"},
                ],
            },
        )
        bob_id = rb.json()["user"]["id"]

        with database.SessionLocal() as db:
            alice_key = db.query(database.User).filter_by(id=alice_id).first().api_key

        alice_c = _login_as("mu_alice", "AliceStrongPassword#1")
        bob_c = _login_as("mu_bob", "BobStrongPassword#1")

        # 1. random_only rejects custom prefix via Web and MCP and REST
        assert alice_c.post("/api/temp-mailboxes", headers=CSRF, json={"domain_id": doms[MU_DOMAIN_A], "prefix": "vip"}).status_code == 403
        r_mcp_bad = _mcp_call(root_c, alice_key, "tools/call", {"name": "create_mailbox", "arguments": {"prefix": "vip", "domain": MU_DOMAIN_A}})
        assert r_mcp_bad.json()["result"].get("isError") is True
        assert "PREFIX_MODE_RANDOM_ONLY" in r_mcp_bad.json()["result"]["content"][0]["text"]
        assert root_c.post("/api/agent/mailboxes", headers={"Authorization": f"Bearer {alice_key}"}, json={"prefix": "vip", "domain": MU_DOMAIN_A}).status_code == 403

        # 2. Ungranted domain rejected
        assert alice_c.post("/api/temp-mailboxes", headers=CSRF, json={"domain_id": doms[MU_DOMAIN_B]}).status_code == 403

        # 3. Auto-generated random temp mailbox succeeds (Web + MCP)
        rt1 = alice_c.post("/api/temp-mailboxes", headers=CSRF, json={"domain_id": doms[MU_DOMAIN_A], "name": "Cursor Trial", "ttl_hours": 500})
        assert rt1.status_code == 200, rt1.text
        t1 = rt1.json()
        assert t1["prefix"].startswith("t-") and t1["is_temp"] is True and t1["name"] == "Cursor Trial"

        r_mcp_ok = _mcp_call(root_c, alice_key, "tools/call", {"name": "create_mailbox", "arguments": {"name": "MCP Signup"}})
        assert r_mcp_ok.status_code == 200
        assert not r_mcp_ok.json()["result"].get("isError")
        t2 = json.loads(r_mcp_ok.json()["result"]["content"][0]["text"])
        assert t2["is_temp"] is True and t2["address"].startswith("t-")

        # 4. Quota (2) enforced
        rt3 = alice_c.post("/api/temp-mailboxes", headers=CSRF, json={"domain_id": doms[MU_DOMAIN_A]})
        assert rt3.status_code == 403 and "TEMP_QUOTA_EXCEEDED" in rt3.text

        # 5. Renew works
        r_ren = alice_c.post(f"/api/mailboxes/{t1['id']}/renew", headers=CSRF, json={"ttl_hours": 72})
        assert r_ren.status_code == 200

        # 6. Switch Alice to namespaced_custom without touching existing t1/t2; Bob uses namespaced_custom
        assert bob_c.post("/api/temp-mailboxes", headers=CSRF, json={"domain_id": doms[MU_DOMAIN_A], "prefix": "admin"}).status_code == 403
        rb1 = bob_c.post("/api/temp-mailboxes", headers=CSRF, json={"domain_id": doms[MU_DOMAIN_A], "prefix": "shop", "name": "Shop"})
        assert rb1.status_code == 200, rb1.text
        assert rb1.json()["prefix"].startswith("bob-shop-")

        # 7. Delete t2 manually -> recorded in mailbox_history with user_deleted
        assert alice_c.delete(f"/api/mailboxes/{t2['id']}", headers=CSRF).status_code == 200

        # 8. Expire t1 -> sweep records expired in mailbox_history and removes from mailboxes
        with database.SessionLocal() as db:
            m1 = db.query(database.Mailbox).filter_by(id=t1["id"]).first()
            m1.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=5)
            db.commit()
            cleaned = multi_user.sweep_expired_temp_mailboxes(
                db,
                deprovision_fn=main.deprovision_system_mailbox,
                cleanup_cache_fn=main._cleanup_mail_cache_files,
            )
            assert cleaned == 1

        # Alice sees both t1 and t2 in her history; Bob sees neither
        ah = alice_c.get("/api/mailbox-history", headers=CSRF).json()["items"]
        bh = bob_c.get("/api/mailbox-history", headers=CSRF).json()["items"]
        assert {h["address"] for h in ah} >= {t1["address"], t2["address"]}
        assert all(h["address"] not in {t1["address"], t2["address"]} for h in bh)
        t1_hist = next(h for h in ah if h["address"] == t1["address"])
        assert t1_hist["name"] == "Cursor Trial" and t1_hist["end_reason"] == "expired"

        # 9. Cross-user history claim protection
        with database.SessionLocal() as db:
            assert multi_user.is_address_claimed_by_other_history(db, t1["address"], bob_id) is True
            assert multi_user.is_address_claimed_by_other_history(db, t1["address"], alice_id) is False

        # 10. Admin restores t1 as permanent mailbox for Alice
        r_rest = admin_c.post(f"/api/admin/mailbox-history/{t1_hist['id']}/restore", headers=CSRF, json={"as_temp": False})
        assert r_rest.status_code == 200, r_rest.text
        assert r_rest.json()["address"] == t1["address"]
        assert r_rest.json()["is_temp"] is False
        assert r_rest.json()["owner_id"] == alice_id

        # Restoring again while active -> 409
        assert admin_c.post(f"/api/admin/mailbox-history/{t1_hist['id']}/restore", headers=CSRF, json={"as_temp": False}).status_code == 409

        # 11. Admin promotes Bob's temp mailbox to permanent
        r_prom = admin_c.post(f"/api/admin/mailboxes/{rb1.json()['id']}/promote", headers=CSRF)
        assert r_prom.status_code == 200 and r_prom.json()["is_temp"] is False

        # 12. Deleting a user deletes their external mailbox rather than transferring credentials
        with database.SessionLocal() as db:
            ext_dom = db.query(database.Domain).filter_by(name="extshare.test").first()
            if not ext_dom:
                ext_dom = database.Domain(user_id=bob_id, name="extshare.test", is_external=True, is_verified=True)
                db.add(ext_dom)
                db.commit()
                db.refresh(ext_dom)
            b_ext = database.Mailbox(domain_id=ext_dom.id, owner_id=bob_id, prefix="bobpriv", address="bobpriv@extshare.test", name="Bob Priv", is_external=True, provider="custom")
            b_ext.set_auth_password("bob-gmail-secret")
            db.add(b_ext)
            db.commit()

        assert admin_c.delete(f"/api/admin/users/{bob_id}?reassign_to_admin=true", headers=CSRF).status_code == 200
        with database.SessionLocal() as db:
            assert db.query(database.Mailbox).filter_by(address="bobpriv@extshare.test").first() is None
