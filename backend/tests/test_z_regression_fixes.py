"""Regression tests for Agent permissions, sessions and mail synchronization."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
import os
import sqlite3
import time
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

import test_security_and_api as fixtures

main = fixtures.main
database = fixtures.database
auth_portal = fixtures.auth_portal


def _admin_client():
    client = TestClient(main.app)
    fixtures._login_client(client, fixtures._current_password())
    fixtures._ensure_policy_and_external_fixtures(client)
    return client


def _build_raw_eml(sender: str, recipient: str, subject: str, body: str, html_body: str = "") -> bytes:
    eml = EmailMessage()
    eml["From"] = sender
    eml["To"] = recipient
    eml["Subject"] = subject
    eml.set_content(body)
    if html_body:
        eml.add_alternative(html_body, subtype="html")
    return eml.as_bytes()


def test_readonly_agent_key_cannot_modify_summary_or_mark_read():
    client = _admin_client()
    key = client.post("/api/auth/rotate-api-key", headers=fixtures.CSRF_HEADERS).json()["api_key"]
    api = TestClient(main.app)
    headers = {"Authorization": f"Bearer {key}"}
    with database.SessionLocal() as db:
        mailbox = db.query(database.Mailbox).filter_by(address="bot@policytest.org").first()
        msg = database.Mail(mailbox_id=mailbox.id, folder="inbox", sender="safe@example.org",
                            recipient=mailbox.address, subject="Read-only regression",
                            body_text="Unmodified body", is_read=False)
        db.add(msg)
        user = db.query(database.User).first()
        original_settings = dict(user.settings or {})
        user.settings = {
            **original_settings,
            "agent_policy": {
                "allow_send": False,
                "allow_triage": False,
                "allow_provision": False,
                "allowed_addresses": [],
            },
        }
        db.commit()
        mid = msg.id
    try:
        # 1. Strict read-only (allow_triage=False, allow_send=False): all mutations denied (403)
        assert api.post(f"/api/agent/mails/{mid}/summary", headers=headers,
                        json={"summary": "Unauthorized edit"}).status_code == 403
        assert api.post(f"/api/agent/mails/{mid}/summary", headers=headers,
                        json={"tags": ["changed"], "mark_read": True}).status_code == 403
        assert api.get(f"/api/agent/mails/{mid}?mark_read=true", headers=headers).status_code == 403
        assert api.get("/api/agent/mails?mark_read=true", headers=headers).status_code == 403
        assert api.get("/api/agent/code?mark_read=true", headers=headers).status_code == 403
        assert api.post("/api/agent/triage", headers=headers,
                        json={"mail_ids": [mid], "is_read": True}).status_code == 403
        assert api.post("/api/agent/drafts", headers=headers,
                        json={"to": "someone@example.org", "subject": "No draft", "text": "blocked"}).status_code == 403
        assert api.post(f"/api/agent/mails/{mid}/summary", headers=headers).status_code == 200
        with database.SessionLocal() as db:
            same = db.get(database.Mail, mid)
            assert same.ai_summary is None and same.tags == [] and same.is_read is False

        # 2. Triage enabled with send still disabled (allow_triage=True, allow_send=False):
        #    summary/mark_read/triage succeed (200), while outbound send remains forbidden (403).
        with database.SessionLocal() as db:
            user = db.query(database.User).first()
            user.settings = {
                **original_settings,
                "agent_policy": {
                    "allow_send": False,
                    "allow_triage": True,
                    "allow_provision": False,
                    "allowed_addresses": [],
                },
            }
            db.commit()

        assert api.post(
            "/api/agent/send",
            headers=headers,
            json={
                "from_address": "bot@policytest.org",
                "to": "target@example.net",
                "subject": "Blocked Send",
                "text": "should fail",
            },
        ).status_code == 403
        assert api.post(
            f"/api/agent/mails/{mid}/summary",
            headers=headers,
            json={"summary": "Allowed triage summary", "tags": ["triaged"]},
        ).status_code == 200
        assert api.get(f"/api/agent/mails/{mid}?mark_read=true", headers=headers).status_code == 200
        with database.SessionLocal() as db:
            updated = db.get(database.Mail, mid)
            assert updated.ai_summary is not None and updated.ai_summary.get("summary") == "Allowed triage summary"
            assert updated.tags == ["triaged"]
            assert updated.is_read is True
    finally:
        with database.SessionLocal() as db:
            user = db.query(database.User).first()
            user.settings = original_settings
            db.commit()


def test_session_logout_revocation_persists_on_disk(tmp_path, monkeypatch):
    monkeypatch.setattr(auth_portal, "_REVOKED_SESSIONS_DB", str(tmp_path / "revoked.db"))
    with database.SessionLocal() as db:
        user = db.query(database.User).first()
        token = auth_portal.create_session_token(user)
        assert auth_portal.verify_session_token(token, user)
        auth_portal._revoke_session_token(token)
        assert not auth_portal.verify_session_token(token, user)
        sig = token.split(".", 1)[1]
        with sqlite3.connect(str(tmp_path / "revoked.db")) as conn:
            assert conn.execute("SELECT expires FROM revoked WHERE sig = ?", (sig,)).fetchone()
        assert auth_portal._is_session_sig_revoked(sig)


def test_code_search_skips_more_than_ten_newer_non_code_emails():
    client = _admin_client()
    with database.SessionLocal() as db:
        mailbox = db.query(database.Mailbox).filter_by(address="bot@policytest.org").first()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        db.add(database.Mail(mailbox_id=mailbox.id, folder="inbox", sender="otp-pager@example.org",
                             recipient=mailbox.address, subject="Verification code: 845926",
                             body_text="Your verification code is 845926", created_at=now))
        for i in range(12):
            db.add(database.Mail(mailbox_id=mailbox.id, folder="inbox", sender="otp-pager@example.org",
                                 recipient=mailbox.address, subject=f"Newsletter issue {i}",
                                 body_text="A regular newsletter with no passcode",
                                 created_at=now + timedelta(seconds=i + 1)))
        db.commit()
    result = client.get("/api/agent/code?address=bot@policytest.org&sender=otp-pager@example.org")
    assert result.status_code == 200
    assert result.json()["verification_code"] == "845926"
    none = client.get("/api/agent/code?address=bot@policytest.org&sender=not-an-otp@example.org")
    assert none.status_code == 200 and none.json()["found"] is False


def test_maildir_sync_preserves_legacy_mail_with_matching_subject_and_sender():
    _admin_client()
    with database.SessionLocal() as db:
        mb = db.query(database.Mailbox).filter_by(address="bot@policytest.org").first()
        old = database.Mail(mailbox_id=mb.id, folder="inbox", sender="sender@example.net",
                            recipient=mb.address, subject="Same subject collision",
                            body_text="Original message must survive", maildir_key=None)
        db.add(old)
        db.commit()
        old_id = old.id
    newdir = os.path.join(fixtures._VMAIL_DIR, "policytest.org", "bot", "Maildir", "new")
    os.makedirs(newdir, exist_ok=True)
    msg = EmailMessage()
    msg["From"] = "sender@example.net"
    msg["To"] = "bot@policytest.org"
    msg["Subject"] = "Same subject collision"
    msg["Message-ID"] = "<second-distinct-message@example.net>"
    msg.set_content("New message body")
    fname = os.path.join(newdir, "regression_unique_message_20261118")
    with open(fname, "wb") as fh:
        fh.write(msg.as_bytes())
    try:
        with database.SessionLocal() as db:
            main._last_sync_ts = 0.0
            main.sync_maildir_to_db(db, force=False)
            original = db.get(database.Mail, old_id)
            assert original.body_text == "Original message must survive"
            assert original.maildir_key is None
            key = f"{original.mailbox_id}:regression_unique_message_20261118"
            fresh = db.query(database.Mail).filter_by(maildir_key=key).first()
            assert fresh is not None and "New message body" in fresh.body_text
    finally:
        os.unlink(fname)


def test_imap_backfill_and_uidvalidity_reset():
    _admin_client()
    with database.SessionLocal() as db:
        domain = db.query(database.Domain).filter_by(name="gmail.com").first()
        mb = database.Mailbox(domain_id=domain.id, prefix="backfill-regression",
                              address="backfill-regression@gmail.com", name="Backfill test",
                              is_external=True, provider="gmail", imap_host="imap.gmail.com", imap_port=993)
        mb.set_auth_password("fake-application-password")
        db.add(mb)
        db.commit()
        mb_id = mb.id
    eml = EmailMessage()
    eml["From"] = "source@example.net"
    eml["To"] = "backfill-regression@gmail.com"
    eml["Subject"] = "IMAP backlog message"
    eml.set_content("Backfill test content")
    raw = eml.as_bytes()

    class FakeIMAP:
        validity = "111"
        def __init__(self, *args, **kwargs): pass
        def login(self, *args): pass
        def _simple_command(self, *args): pass
        def select(self, *args, **kwargs): return ("OK", [b"50"])
        def response(self, code): return ("UIDVALIDITY", [self.validity.encode()])
        def uid(self, action, *args):
            if action == "search":
                return ("OK", [b" ".join(str(i).encode() for i in range(1, 51))])
            if action == "fetch":
                return ("OK", [(b"1 (FLAGS ())", raw)])
            raise AssertionError(action)
        def logout(self): pass

    with patch.object(main, "validate_external_mail_endpoint", return_value=["127.0.0.1"]), \
         patch.object(main, "SafeIMAP4_SSL", FakeIMAP):
        with database.SessionLocal() as db:
            mailbox = db.get(database.Mailbox, mb_id)
            assert main.sync_single_external_mailbox(db, mailbox, max_fetch=40) == 40
            assert main.sync_single_external_mailbox(db, mailbox, max_fetch=40) == 10
            assert db.query(database.Mail).filter_by(mailbox_id=mb_id).count() == 50
            assert mailbox.imap_uidvalidity == "111"
            first = db.query(database.Mail).filter_by(maildir_key=f"imap:{mb_id}:111:1").first()
            assert first is not None

            FakeIMAP.validity = "222"
            assert main.sync_single_external_mailbox(db, mailbox, max_fetch=40) == 40
            assert db.query(database.Mail).filter_by(mailbox_id=mb_id).count() == 90
            assert mailbox.imap_uidvalidity == "222"
            assert db.query(database.Mail).filter_by(maildir_key=f"imap:{mb_id}:222:1").first() is not None
            # Never return an old numeric UID from a newly rebuilt remote mailbox.
            assert main.load_raw_mime_message(db, first) is None


def test_imap_4000_backlog_prioritizes_new_incoming_mail():
    client = _admin_client()
    with database.SessionLocal() as db:
        domain = db.query(database.Domain).filter_by(name="gmail.com").first()
        mb = database.Mailbox(
            domain_id=domain.id,
            prefix="backlog-4000",
            address="backlog-4000@gmail.com",
            name="4K Backlog",
            is_external=True,
            provider="gmail",
            imap_host="imap.gmail.com",
            imap_port=993,
        )
        mb.set_auth_password("fake-application-password")
        db.add(mb)
        db.commit()
        mb_id = mb.id

    class Fake4KIMAP:
        max_uid = 4000
        def __init__(self, *args, **kwargs): pass
        def login(self, *args): pass
        def _simple_command(self, *args): pass
        def select(self, *args, **kwargs): return ("OK", [str(self.max_uid).encode()])
        def response(self, code): return ("UIDVALIDITY", [b"700"])
        def uid(self, action, *args):
            if action == "search":
                return ("OK", [b" ".join(str(i).encode() for i in range(1, self.max_uid + 1))])
            if action == "fetch":
                uid_s = str(args[0])
                if uid_s == "4001":
                    raw = _build_raw_eml(
                        "otp@service.example",
                        "backlog-4000@gmail.com",
                        "Your login verification code",
                        "Your login code is 619402.",
                    )
                else:
                    raw = _build_raw_eml(
                        "archive@example.net",
                        "backlog-4000@gmail.com",
                        f"Historical email #{uid_s}",
                        f"Archive message {uid_s}",
                    )
                return ("OK", [(b"1 (FLAGS ())", raw)])
            raise AssertionError(action)
        def logout(self): pass

    with patch.object(main, "validate_external_mail_endpoint", return_value=["127.0.0.1"]), \
         patch.object(main, "SafeIMAP4_SSL", Fake4KIMAP):
        with database.SessionLocal() as db:
            mailbox = db.get(database.Mailbox, mb_id)
            assert main.sync_single_external_mailbox(db, mailbox, max_fetch=40) == 40
            # Newest UIDs (4000..3971) and first cursor slice (1..10) arrive immediately.
            assert db.query(database.Mail).filter_by(maildir_key=f"imap:{mb_id}:700:4000").first() is not None
            assert db.query(database.Mail).filter_by(maildir_key=f"imap:{mb_id}:700:1").first() is not None
            assert mailbox.imap_backfill_cursor == 10
            # Reset cooldown so Agent query fetches UID 4001 immediately despite ~3,960 backlog items left.
            mailbox.last_synced_at = None
            db.commit()
            main._ext_mb_last_sync_ts.pop(mb_id, None)

        Fake4KIMAP.max_uid = 4001
        code_resp = client.get("/api/agent/code?address=backlog-4000@gmail.com")
        assert code_resp.status_code == 200
        payload = code_resp.json()
        assert payload["found"] is True
        assert payload["verification_code"] == "619402"


def test_imap_continuous_new_arrivals_never_starve_historical_backfill():
    _admin_client()
    with database.SessionLocal() as db:
        domain = db.query(database.Domain).filter_by(name="gmail.com").first()
        mb = database.Mailbox(
            domain_id=domain.id,
            prefix="continuous-stream",
            address="continuous-stream@gmail.com",
            name="Continuous Stream",
            is_external=True,
            provider="gmail",
            imap_host="imap.gmail.com",
            imap_port=993,
        )
        mb.set_auth_password("fake-application-password")
        db.add(mb)
        db.commit()
        mb_id = mb.id

    class StreamingIMAP:
        max_uid = 40
        def __init__(self, *args, **kwargs): pass
        def login(self, *args): pass
        def _simple_command(self, *args): pass
        def select(self, *args, **kwargs): return ("OK", [str(self.max_uid).encode()])
        def response(self, code): return ("UIDVALIDITY", [b"500"])
        def uid(self, action, *args):
            if action == "search":
                return ("OK", [b" ".join(str(i).encode() for i in range(1, self.max_uid + 1))])
            if action == "fetch":
                uid_s = str(args[0])
                raw = _build_raw_eml(
                    "stream@example.net",
                    "continuous-stream@gmail.com",
                    f"Message {uid_s}",
                    f"Body for UID {uid_s}",
                )
                return ("OK", [(b"1 (FLAGS ())", raw)])
            raise AssertionError(action)
        def logout(self): pass

    with patch.object(main, "validate_external_mail_endpoint", return_value=["127.0.0.1"]), \
         patch.object(main, "SafeIMAP4_SSL", StreamingIMAP):
        with database.SessionLocal() as db:
            mailbox = db.get(database.Mailbox, mb_id)
            # Cycle 1: initial 40 backlog with max_fetch=12 (9 newest + 3 cursor backfill).
            assert main.sync_single_external_mailbox(db, mailbox, max_fetch=12, mode="hybrid") == 12
            assert mailbox.imap_backfill_cursor == 3

            prev_cursor = mailbox.imap_backfill_cursor
            for _ in range(5):
                # 9 brand-new arrivals match realtime_quota before every sync cycle.
                StreamingIMAP.max_uid += 9
                main.sync_single_external_mailbox(db, mailbox, max_fetch=12, mode="hybrid")
                newest_key = f"imap:{mb_id}:500:{StreamingIMAP.max_uid}"
                assert db.query(database.Mail).filter_by(maildir_key=newest_key).first() is not None
                assert mailbox.imap_backfill_cursor > prev_cursor
                prev_cursor = mailbox.imap_backfill_cursor

            # Once bursts settle, dedicated backfill finishes draining every remaining historical message.
            for _ in range(10):
                if main.backfill_single_external_mailbox(db, mailbox, max_fetch=12) == 0:
                    break
            keys = [
                r[0] for r in db.query(database.Mail.maildir_key).filter_by(mailbox_id=mb_id).all()
            ]
            assert len(keys) == StreamingIMAP.max_uid
            assert len(set(keys)) == StreamingIMAP.max_uid


def test_agent_code_returns_pure_magic_link_and_skips_newsletters():
    client = _admin_client()
    with database.SessionLocal() as db:
        pol_dom = db.query(database.Domain).filter_by(name="policytest.org").first()
        mb = database.Mailbox(
            domain_id=pol_dom.id,
            prefix="magicbox",
            address="magicbox@policytest.org",
            name="MagicBox",
        )
        db.add(mb)
        db.commit()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        db.add(database.Mail(
            mailbox_id=mb.id,
            folder="inbox",
            sender="auth@saas.example",
            recipient=mb.address,
            subject="Sign in with your Magic Link",
            body_text="Open https://auth.saas.example/magic/verify?token=ml_9f8e7d6c5b4a",
            body_html=(
                '<a href="https://saas.example/unsubscribe?u=1">Unsubscribe</a>'
                '<a href="https://auth.saas.example/magic/verify?token=ml_9f8e7d6c5b4a">Sign in</a>'
            ),
            created_at=now - timedelta(minutes=2),
        ))
        for i in range(6):
            db.add(database.Mail(
                mailbox_id=mb.id,
                folder="inbox",
                sender="news@saas.example",
                recipient=mb.address,
                subject=f"Weekly Product Update #{i}",
                body_text="Read https://saas.example/blog/post and https://saas.example/login",
                body_html='<a href="https://saas.example/unsubscribe">Unsubscribe</a>',
                created_at=now - timedelta(seconds=60 - i),
            ))
        db.commit()

    res = client.get("/api/agent/code?address=magicbox@policytest.org")
    assert res.status_code == 200
    body = res.json()
    assert body["found"] is True
    assert body["verification_code"] is None
    assert body["links"][0] == "https://auth.saas.example/magic/verify?token=ml_9f8e7d6c5b4a"
    assert body["mail"]["subject"] == "Sign in with your Magic Link"


def test_agent_code_ignores_stale_otp_and_prefers_newer_magic_link():
    client = _admin_client()
    with database.SessionLocal() as db:
        pol_dom = db.query(database.Domain).filter_by(name="policytest.org").first()
        mb_stale = database.Mailbox(
            domain_id=pol_dom.id, prefix="staleotp", address="staleotp@policytest.org", name="StaleOTP"
        )
        mb_pref = database.Mailbox(
            domain_id=pol_dom.id, prefix="otpvslink", address="otpvslink@policytest.org", name="OtpVsLink"
        )
        db.add_all([mb_stale, mb_pref])
        db.commit()
        now = datetime.now(timezone.utc).replace(tzinfo=None)

        db.add(database.Mail(
            mailbox_id=mb_stale.id,
            folder="inbox",
            sender="security@old.example",
            recipient=mb_stale.address,
            subject="Old verification code 334455",
            body_text="Your verification code is 334455",
            created_at=now - timedelta(days=90),
        ))
        db.commit()

    # 3-month-old OTP must NOT be returned under default window.
    stale_only = client.get("/api/agent/code?address=staleotp@policytest.org")
    assert stale_only.status_code == 200
    assert stale_only.json()["found"] is False

    # Adding a brand-new Magic Link returns the new link, never the 3-month-old OTP.
    with database.SessionLocal() as db:
        mb_stale = db.query(database.Mailbox).filter_by(address="staleotp@policytest.org").first()
        mb_pref = db.query(database.Mailbox).filter_by(address="otpvslink@policytest.org").first()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        db.add(database.Mail(
            mailbox_id=mb_stale.id,
            folder="inbox",
            sender="auth@new.example",
            recipient=mb_stale.address,
            subject="Complete your login",
            body_text="Use https://auth.new.example/confirm?token=fresh_magic_xyz to finish.",
            created_at=now,
        ))
        # Seed recent OTP followed by newer Magic Link and newest newsletter.
        db.add(database.Mail(
            mailbox_id=mb_pref.id,
            folder="inbox",
            sender="auth@app.example",
            recipient=mb_pref.address,
            subject="OTP 112233",
            body_text="Your OTP code is 112233",
            created_at=now - timedelta(minutes=5),
        ))
        db.add(database.Mail(
            mailbox_id=mb_pref.id,
            folder="inbox",
            sender="auth@app.example",
            recipient=mb_pref.address,
            subject="Magic Login Link",
            body_text="Click https://app.example/auth/v1/verify?token=newer_ml_777 to sign in.",
            created_at=now - timedelta(seconds=10),
        ))
        db.add(database.Mail(
            mailbox_id=mb_pref.id,
            folder="inbox",
            sender="digest@app.example",
            recipient=mb_pref.address,
            subject="Monthly Digest",
            body_text="Plain summary with no code or verification link.",
            created_at=now,
        ))
        db.commit()

    stale_res = client.get("/api/agent/code?address=staleotp@policytest.org")
    assert stale_res.status_code == 200
    assert stale_res.json()["found"] is True
    assert stale_res.json()["verification_code"] is None
    assert stale_res.json()["links"][0] == "https://auth.new.example/confirm?token=fresh_magic_xyz"

    pref_code = client.get("/api/agent/code?address=otpvslink@policytest.org")
    assert pref_code.status_code == 200
    assert pref_code.json()["mail"]["subject"] == "Magic Login Link"
    assert pref_code.json()["verification_code"] is None
    assert pref_code.json()["links"][0] == "https://app.example/auth/v1/verify?token=newer_ml_777"

    # /api/agent/mails/latest always returns the newest matching email.
    latest = client.get("/api/agent/mails/latest?address=otpvslink@policytest.org")
    assert latest.status_code == 200
    assert latest.json()["mail"]["subject"] == "Monthly Digest"


def test_agent_rapid_local_maildir_polling_and_targeted_external_sync():
    client = _admin_client()
    api_key = client.post("/api/auth/rotate-api-key", headers=fixtures.CSRF_HEADERS).json()["api_key"]
    agent = TestClient(main.app)
    hdrs = {"Authorization": f"Bearer {api_key}"}

    with database.SessionLocal() as db:
        ext_dom = db.query(database.Domain).filter_by(name="gmail.com").first()
        for pfx in ("rapidtarget1", "rapidtarget2"):
            mb = database.Mailbox(
                domain_id=ext_dom.id,
                prefix=pfx,
                address=f"{pfx}@gmail.com",
                name=pfx,
                is_external=True,
                provider="gmail",
                imap_host="imap.gmail.com",
                imap_port=993,
            )
            mb.set_auth_password("fake-application-password")
            db.add(mb)
        db.commit()
        ext_ids = {
            r.address: r.id
            for r in db.query(database.Mailbox).filter(
                database.Mailbox.address.in_(["rapidtarget1@gmail.com", "rapidtarget2@gmail.com"])
            ).all()
        }

    newdir = os.path.join(fixtures._VMAIL_DIR, "policytest.org", "rapidpoll", "Maildir", "new")
    os.makedirs(newdir, exist_ok=True)
    eml_path = os.path.join(newdir, "rapid_local_otp_001")
    ext_calls = []

    def _spy_single(db_sess, mb, max_fetch=40, mode="hybrid"):
        ext_calls.append(mb.address)
        return 0

    try:
        with patch.object(main, "sync_all_external_mailboxes", side_effect=AssertionError("global sync must not run")), \
             patch.object(main, "sync_single_external_mailbox", side_effect=_spy_single):
            # Force _last_sync_ts to right now before rapid polling to verify local Maildir bypasses 2s throttle.
            main._last_sync_ts = time.time()
            first_poll = agent.get("/api/agent/code?address=rapidpoll@policytest.org", headers=hdrs)
            assert first_poll.status_code == 200
            assert first_poll.json()["found"] is False

            with open(eml_path, "wb") as fh:
                fh.write(_build_raw_eml(
                    "auth@localtest.example",
                    "rapidpoll@policytest.org",
                    "Instant Local Code 908172",
                    "Your verification code is 908172",
                ))
            # Poll immediately (< 100ms later) without resetting _last_sync_ts.
            second_poll = agent.get("/api/agent/code?address=rapidpoll@policytest.org", headers=hdrs)
            assert second_poll.status_code == 200
            assert second_poll.json()["found"] is True
            assert second_poll.json()["verification_code"] == "908172"
            assert ext_calls == []

            # Targeting rapidtarget1@gmail.com must sync ONLY rapidtarget1, never rapidtarget2.
            for eid in ext_ids.values():
                main._ext_mb_last_sync_ts.pop(eid, None)
            ext_poll = agent.get("/api/agent/code?address=rapidtarget1@gmail.com", headers=hdrs)
            assert ext_poll.status_code == 200
            assert ext_calls == ["rapidtarget1@gmail.com"]
    finally:
        if os.path.exists(eml_path):
            os.unlink(eml_path)


def test_concurrent_authenticated_requests_and_revocation_db_503():
    client = _admin_client()
    cookie_val = client.cookies.get(auth_portal.COOKIE_NAME)
    assert cookie_val

    def _hit(idx: int):
        path = ("/api/auth/me", "/api/mails", "/api/mails/counts")[idx % 3]
        c = TestClient(main.app)
        c.cookies.set(auth_portal.COOKIE_NAME, cookie_val)
        return c.get(path).status_code

    with ThreadPoolExecutor(max_workers=25) as pool:
        statuses = list(pool.map(_hit, range(40)))
    assert all(code == 200 for code in statuses), f"Unexpected statuses: {statuses}"

    rev_db = os.path.abspath(auth_portal._REVOKED_SESSIONS_DB)
    with sqlite3.connect(rev_db) as conn:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    assert str(mode).lower() == "wal"

    real_connect = auth_portal.sqlite3.connect

    def _broken_rev_connect(target, *args, **kwargs):
        if os.path.abspath(str(target)) == rev_db:
            raise sqlite3.OperationalError("database is locked")
        return real_connect(target, *args, **kwargs)

    with patch.object(auth_portal.sqlite3, "connect", side_effect=_broken_rev_connect):
        degraded = client.get("/api/mails")
        assert degraded.status_code == 503


def test_logout_cookie_rejected_after_simulated_restart():
    client = _admin_client()
    cookie_val = client.cookies.get(auth_portal.COOKIE_NAME)
    assert cookie_val
    assert client.get("/api/auth/me").status_code == 200

    out = client.post("/api/auth/logout", headers=fixtures.CSRF_HEADERS)
    assert out.status_code == 200

    # Clear process-local initialization cache to simulate a fresh server process restart.
    auth_portal._INITIALIZED_REVOCATION_DBS.clear()
    restarted = TestClient(main.app)
    restarted.cookies.set(auth_portal.COOKIE_NAME, cookie_val)
    assert restarted.get("/api/auth/me").status_code == 401
    assert restarted.get("/api/mails").status_code == 401


def test_targeted_local_maildir_scan_skips_unrelated_mailboxes():
    client = _admin_client()
    api_key = client.post("/api/auth/rotate-api-key", headers=fixtures.CSRF_HEADERS).json()["api_key"]
    agent = TestClient(main.app)
    hdrs = {"Authorization": f"Bearer {api_key}"}

    target_dir = os.path.join(fixtures._VMAIL_DIR, "policytest.org", "targetscan", "Maildir", "new")
    unrelated_dir = os.path.join(fixtures._VMAIL_DIR, "policytest.org", "unrelatedscan", "Maildir", "new")
    os.makedirs(target_dir, exist_ok=True)
    os.makedirs(unrelated_dir, exist_ok=True)
    target_eml = os.path.join(target_dir, "target_otp_001")
    unrelated_eml = os.path.join(unrelated_dir, "unrelated_otp_001")

    with open(target_eml, "wb") as fh:
        fh.write(_build_raw_eml("auth@svc.example", "targetscan@policytest.org", "Target Code 135790", "Code: 135790"))
    with open(unrelated_eml, "wb") as fh:
        fh.write(_build_raw_eml("auth@svc.example", "unrelatedscan@policytest.org", "Other Code 246810", "Code: 246810"))

    try:
        main._last_sync_ts = time.time()
        res = agent.get("/api/agent/code?address=targetscan@policytest.org", headers=hdrs)
        assert res.status_code == 200
        assert res.json()["found"] is True
        assert res.json()["verification_code"] == "135790"

        # Sibling mailbox must NOT have been scanned or imported during targeted poll.
        with database.SessionLocal() as db:
            assert db.query(database.Mailbox).filter_by(address="unrelatedscan@policytest.org").first() is None
            main.sync_maildir_to_db(db, force=True, sync_external=False)
            assert db.query(database.Mailbox).filter_by(address="unrelatedscan@policytest.org").first() is not None
    finally:
        for p in (target_eml, unrelated_eml):
            if os.path.exists(p):
                os.unlink(p)


def test_unique_maildir_key_constraint_prevents_duplicate_import():
    _admin_client()
    with database.SessionLocal() as db:
        ext_dom = db.query(database.Domain).filter_by(name="gmail.com").first()
        pol_dom = db.query(database.Domain).filter_by(name="policytest.org").first()
        local_mb = database.Mailbox(domain_id=pol_dom.id, prefix="uniqcheck", address="uniqcheck@policytest.org", name="Uniq")
        ext_mb = database.Mailbox(
            domain_id=ext_dom.id,
            prefix="racetest",
            address="racetest@gmail.com",
            name="RaceTest",
            is_external=True,
            provider="gmail",
            imap_host="imap.gmail.com",
            imap_port=993,
        )
        ext_mb.set_auth_password("fake-application-password")
        db.add_all([local_mb, ext_mb])
        db.commit()
        local_id, ext_id = local_mb.id, ext_mb.id

        # NULL maildir_key rows may coexist freely (e.g. outbound/legacy mails),
        # while duplicate non-NULL (mailbox_id, maildir_key) must fail cleanly.
        db.add_all([
            database.Mail(mailbox_id=local_id, folder="sent", sender="a@b.com", recipient="c@d.com", subject="S1", maildir_key=None),
            database.Mail(mailbox_id=local_id, folder="sent", sender="a@b.com", recipient="c@d.com", subject="S2", maildir_key=None),
            database.Mail(mailbox_id=local_id, folder="inbox", sender="a@b.com", recipient="c@d.com", subject="K1", maildir_key=f"{local_id}:dup_msg"),
        ])
        db.commit()

        dup_err = False
        try:
            db.add(database.Mail(mailbox_id=local_id, folder="inbox", sender="a@b.com", recipient="c@d.com", subject="K1-dup", maildir_key=f"{local_id}:dup_msg"))
            db.commit()
        except IntegrityError:
            dup_err = True
            db.rollback()
        assert dup_err is True

    # Simulate another worker inserting UID 2 while Worker 1 is mid-FETCH across UIDs 1..3.
    class RacingIMAP:
        def __init__(self, *args, **kwargs): pass
        def login(self, *args): pass
        def _simple_command(self, *args): pass
        def select(self, *args, **kwargs): return ("OK", [b"3"])
        def response(self, code): return ("UIDVALIDITY", [b"888"])
        def uid(self, action, *args):
            if action == "search":
                return ("OK", [b"1 2 3"])
            if action == "fetch":
                uid_s = str(args[0])
                if uid_s == "2":
                    with database.SessionLocal() as other_worker_db:
                        other_worker_db.add(database.Mail(
                            mailbox_id=ext_id,
                            folder="inbox",
                            sender="other@example.net",
                            recipient="racetest@gmail.com",
                            subject="Worker 2 won UID 2",
                            body_text="Winner",
                            maildir_key=f"imap:{ext_id}:888:2",
                        ))
                        other_worker_db.commit()
                raw = _build_raw_eml("src@example.net", "racetest@gmail.com", f"UID {uid_s}", f"Body {uid_s}")
                return ("OK", [(b'1 (FLAGS () INTERNALDATE "18-Nov-2026 10:00:00 +0000")', raw)])
            raise AssertionError(action)
        def logout(self): pass

    with patch.object(main, "validate_external_mail_endpoint", return_value=["127.0.0.1"]), \
         patch.object(main, "SafeIMAP4_SSL", RacingIMAP):
        with database.SessionLocal() as db:
            mb = db.get(database.Mailbox, ext_id)
            imported = main.sync_single_external_mailbox(db, mb, max_fetch=10)
            assert imported == 2  # UIDs 1 and 3 succeed; UID 2 conflict skipped via savepoint
            rows = db.query(database.Mail).filter_by(mailbox_id=ext_id).all()
            assert len(rows) == 3
            assert len({r.maildir_key for r in rows}) == 3


def test_agent_code_uses_server_received_at_and_clamps_future_dates():
    client = _admin_client()
    newdir = os.path.join(fixtures._VMAIL_DIR, "policytest.org", "clockskew", "Maildir", "new")
    os.makedirs(newdir, exist_ok=True)
    spoof_future_file = os.path.join(newdir, "spoof_future_old_otp")
    clock_skew_file = os.path.join(newdir, "skewed_fresh_otp")

    eml_future = EmailMessage()
    eml_future["From"] = "spammer@evil.example"
    eml_future["To"] = "clockskew@policytest.org"
    eml_future["Subject"] = "Future Code 999111"
    eml_future["Date"] = "Thu, 01 Jan 2099 00:00:00 +0000"
    eml_future.set_content("Your code is 999111")

    with open(spoof_future_file, "wb") as fh:
        fh.write(eml_future.as_bytes())
    two_hours_ago = time.time() - 7200
    os.utime(spoof_future_file, (two_hours_ago, two_hours_ago))

    try:
        # Spoofed future Date + 2h-old mtime must be clamped and excluded from 30m window.
        res1 = client.get("/api/agent/code?address=clockskew@policytest.org")
        assert res1.status_code == 200
        assert res1.json()["found"] is False

        with database.SessionLocal() as db:
            row = db.query(database.Mail).filter_by(subject="Future Code 999111").first()
            assert row is not None
            now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
            assert row.created_at <= now_naive + timedelta(minutes=5)
            assert (now_naive - row.received_at) > timedelta(minutes=90)

        # Now deliver a legitimate email whose sender clock is 3h slow, but server mtime is now.
        eml_slow = EmailMessage()
        eml_slow["From"] = "otp@valid.example"
        eml_slow["To"] = "clockskew@policytest.org"
        eml_slow["Subject"] = "Real Fresh Code 518293"
        eml_slow["Date"] = (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%a, %d %b %Y %H:%M:%S +0000")
        eml_slow.set_content("Your verification code is 518293")
        with open(clock_skew_file, "wb") as fh:
            fh.write(eml_slow.as_bytes())

        res2 = client.get("/api/agent/code?address=clockskew@policytest.org")
        assert res2.status_code == 200
        assert res2.json()["found"] is True
        assert res2.json()["verification_code"] == "518293"

        # Historical IMAP backfill carrying 2024 INTERNALDATE must NOT match the 30-min OTP window.
        with database.SessionLocal() as db:
            ext_dom = db.query(database.Domain).filter_by(name="gmail.com").first()
            ext_mb = database.Mailbox(
                domain_id=ext_dom.id,
                prefix="internaldate",
                address="internaldate@gmail.com",
                name="InternalDate",
                is_external=True,
                provider="gmail",
                imap_host="imap.gmail.com",
                imap_port=993,
            )
            ext_mb.set_auth_password("fake-application-password")
            db.add(ext_mb)
            db.commit()
            ext_id = ext_mb.id

        class OldInternalDateIMAP:
            def __init__(self, *args, **kwargs): pass
            def login(self, *args): pass
            def _simple_command(self, *args): pass
            def select(self, *args, **kwargs): return ("OK", [b"1"])
            def response(self, code): return ("UIDVALIDITY", [b"600"])
            def uid(self, action, *args):
                if action == "search":
                    return ("OK", [b"1"])
                if action == "fetch":
                    raw = _build_raw_eml(
                        "old@service.example",
                        "internaldate@gmail.com",
                        "Old Backfill Code 445566",
                        "Your code is 445566",
                    )
                    return ("OK", [(b'1 (FLAGS (\\Seen) INTERNALDATE "01-May-2024 10:00:00 +0000")', raw)])
                raise AssertionError(action)
            def logout(self): pass

        with patch.object(main, "validate_external_mail_endpoint", return_value=["127.0.0.1"]), \
             patch.object(main, "SafeIMAP4_SSL", OldInternalDateIMAP):
            with database.SessionLocal() as db:
                mb = db.get(database.Mailbox, ext_id)
                assert main.sync_single_external_mailbox(db, mb, max_fetch=10) == 1
                old_row = db.query(database.Mail).filter_by(mailbox_id=ext_id).first()
                assert old_row.received_at.year == 2024

            old_res = client.get("/api/agent/code?address=internaldate@gmail.com")
            assert old_res.status_code == 200
            assert old_res.json()["found"] is False
    finally:
        for p in (spoof_future_file, clock_skew_file):
            if os.path.exists(p):
                os.unlink(p)


def test_magic_link_ignores_verify_keyword_in_domain_hostname():
    client = _admin_client()
    assert main.extract_verification_links(
        "Weekly Digest",
        "Read https://verify-news.example/articles/weekly and https://confirm-blog.example/post/42",
        "",
    ) == []

    with database.SessionLocal() as db:
        pol_dom = db.query(database.Domain).filter_by(name="policytest.org").first()
        mb = database.Mailbox(domain_id=pol_dom.id, prefix="hostfalsepos", address="hostfalsepos@policytest.org", name="HostFP")
        db.add(mb)
        db.commit()
        db.add(database.Mail(
            mailbox_id=mb.id,
            folder="inbox",
            sender="newsletter@verify-news.example",
            recipient=mb.address,
            subject="Daily Editorial",
            body_text="Read today's highlights at https://verify-news.example/articles/weekly",
            body_html='<a href="https://verify-news.example/articles/weekly">Read article</a>',
        ))
        db.commit()

    res = client.get("/api/agent/code?address=hostfalsepos@policytest.org")
    assert res.status_code == 200
    assert res.json()["found"] is False


def test_init_db_preserves_conflicting_duplicate_maildir_keys_without_deletion(tmp_path):
    legacy_db = tmp_path / "legacy_dups.sqlite3"
    with sqlite3.connect(str(legacy_db)) as raw:
        raw.execute(
            """
            CREATE TABLE mails (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mailbox_id INTEGER,
                folder VARCHAR(30),
                sender VARCHAR(150),
                recipient VARCHAR(150),
                subject VARCHAR(255),
                preview VARCHAR(255),
                body_html TEXT,
                body_text TEXT,
                has_attachments BOOLEAN,
                attachments_json TEXT,
                is_read BOOLEAN,
                is_starred BOOLEAN,
                is_deleted BOOLEAN,
                tags_json TEXT,
                maildir_key VARCHAR(255),
                maildir_path VARCHAR(500),
                message_id VARCHAR(255),
                created_at DATETIME
            )
            """
        )
        raw.execute(
            "INSERT INTO mails (mailbox_id, folder, sender, recipient, subject, body_text, tags_json, maildir_key, created_at) "
            "VALUES (1, 'inbox', 'a@example.net', 'u@example.com', 'First', 'First unique body', '[\"vip\"]', '1:legacy_dup', '2026-10-01 09:00:00')"
        )
        raw.execute(
            "INSERT INTO mails (mailbox_id, folder, sender, recipient, subject, body_text, tags_json, maildir_key, created_at) "
            "VALUES (1, 'inbox', 'b@example.net', 'u@example.com', 'Second', 'Distinct preserved body', '[\"manual\"]', '1:legacy_dup', '2026-10-02 09:00:00')"
        )
        raw.commit()

    temp_engine = create_engine(f"sqlite:///{legacy_db}")
    try:
        database.run_migrations_on_engine(temp_engine)
        with sqlite3.connect(str(legacy_db)) as conn:
            rows = conn.execute(
                "SELECT id, maildir_key, body_text, tags_json, received_at FROM mails ORDER BY id ASC"
            ).fetchall()
            assert len(rows) == 2
            assert rows[0][1] == "1:legacy_dup"
            assert rows[0][2] == "First unique body"
            assert rows[1][1] == "1:legacy_dup#conflict#2"
            assert rows[1][2] == "Distinct preserved body"
            assert rows[1][3] == '["manual"]'
            assert rows[0][4] is not None and rows[1][4] is not None

            audit_rows = conn.execute(
                "SELECT mail_id, mailbox_id, original_maildir_key, renamed_maildir_key FROM migration_conflict_audit"
            ).fetchall()
            assert audit_rows == [(2, 1, "1:legacy_dup", "1:legacy_dup#conflict#2")]

            idx_rows = conn.execute("PRAGMA index_list(mails)").fetchall()
            idx_names = {r[1]: r[2] for r in idx_rows}
            assert idx_names.get("uq_mails_mailbox_maildir_key") == 1
            assert "ix_mails_mb_folder_received" in idx_names
    finally:
        temp_engine.dispose()


def test_provisioning_and_deprovisioning_failures_prevent_db_filesystem_drift():
    client = _admin_client()
    with database.SessionLocal() as db:
        pol_dom = db.query(database.Domain).filter_by(name="policytest.org").first()
        pol_dom_id = pol_dom.id

    # 1. Provisioning write failure rolls back DB creation on both admin & agent endpoints.
    with patch.object(main, "_atomic_write_text", side_effect=OSError("disk full")):
        r_admin = client.post(
            f"/api/domains/{pol_dom_id}/mailboxes",
            json={"prefix": "provfail1", "name": "ProvFail1"},
            headers=fixtures.CSRF_HEADERS,
        )
        assert r_admin.status_code == 500

        r_agent = client.post(
            "/api/agent/mailboxes",
            json={"prefix": "provfail2", "domain": "policytest.org"},
            headers=fixtures.CSRF_HEADERS,
        )
        assert r_agent.status_code == 500

    with database.SessionLocal() as db:
        assert db.query(database.Mailbox).filter_by(address="provfail1@policytest.org").first() is None
        assert db.query(database.Mailbox).filter_by(address="provfail2@policytest.org").first() is None

    # 2. Failed Maildir archival aborts delete BEFORE dropping the DB record; succeeding delete never resurrects.
    created = client.post(
        f"/api/domains/{pol_dom_id}/mailboxes",
        json={"prefix": "delguard", "name": "DelGuard"},
        headers=fixtures.CSRF_HEADERS,
    )
    assert created.status_code == 200
    mb_id = created.json()["id"]

    with patch.object(main.shutil, "move", side_effect=PermissionError("busy")):
        fail_del = client.delete(f"/api/mailboxes/{mb_id}", headers=fixtures.CSRF_HEADERS)
        assert fail_del.status_code == 500

    with database.SessionLocal() as db:
        assert db.get(database.Mailbox, mb_id) is not None

    ok_del = client.delete(f"/api/mailboxes/{mb_id}", headers=fixtures.CSRF_HEADERS)
    assert ok_del.status_code == 200
    with database.SessionLocal() as db:
        assert db.get(database.Mailbox, mb_id) is None
        main.sync_maildir_to_db(db, force=True, sync_external=False)
        assert db.query(database.Mailbox).filter_by(address="delguard@policytest.org").first() is None


def test_imap_partial_fetch_failure_surfaces_partial_error_status():
    client = _admin_client()
    with database.SessionLocal() as db:
        ext_dom = db.query(database.Domain).filter_by(name="gmail.com").first()
        mb = database.Mailbox(
            domain_id=ext_dom.id,
            prefix="partialfail",
            address="partialfail@gmail.com",
            name="PartialFail",
            is_external=True,
            provider="gmail",
            imap_host="imap.gmail.com",
            imap_port=993,
        )
        mb.set_auth_password("fake-application-password")
        db.add(mb)
        db.commit()
        mb_id = mb.id

    class FlakyUIDIMAP:
        fail_uid_2 = True
        def __init__(self, *args, **kwargs): pass
        def login(self, *args): pass
        def _simple_command(self, *args): pass
        def select(self, *args, **kwargs): return ("OK", [b"3"])
        def response(self, code): return ("UIDVALIDITY", [b"901"])
        def uid(self, action, *args):
            if action == "search":
                return ("OK", [b"1 2 3"])
            if action == "fetch":
                uid_s = str(args[0])
                if uid_s == "2" and self.fail_uid_2:
                    return ("NO", [b"Temporary backend timeout"])
                raw = _build_raw_eml("src@example.net", "partialfail@gmail.com", f"Mail {uid_s}", f"Body {uid_s}")
                return ("OK", [(b'1 (FLAGS () INTERNALDATE "19-Nov-2026 08:00:00 +0000")', raw)])
            raise AssertionError(action)
        def logout(self): pass

    with patch.object(main, "validate_external_mail_endpoint", return_value=["127.0.0.1"]), \
         patch.object(main, "SafeIMAP4_SSL", FlakyUIDIMAP):
        r1 = client.post(f"/api/external-mailboxes/{mb_id}/sync", headers=fixtures.CSRF_HEADERS)
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["status"] == "partial_error"
        assert d1["new_mails"] == 2
        assert "UID 2" in d1["sync_status"]
        assert "detail" in d1

        FlakyUIDIMAP.fail_uid_2 = False
        r2 = client.post(f"/api/external-mailboxes/{mb_id}/sync", headers=fixtures.CSRF_HEADERS)
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["status"] == "ok"
        assert d2["new_mails"] == 1
        assert d2["sync_status"] == "ok"


def test_agent_allow_sync_policy_and_indexed_received_at_query():
    client = _admin_client()
    api_key = client.post("/api/auth/rotate-api-key", headers=fixtures.CSRF_HEADERS).json()["api_key"]
    agent = TestClient(main.app)
    hdrs = {"Authorization": f"Bearer {api_key}"}

    with database.SessionLocal() as db:
        ext_dom = db.query(database.Domain).filter_by(name="gmail.com").first()
        mb = database.Mailbox(
            domain_id=ext_dom.id,
            prefix="syncpol",
            address="syncpol@gmail.com",
            name="SyncPolicy",
            is_external=True,
            provider="gmail",
            imap_host="imap.gmail.com",
            imap_port=993,
        )
        mb.set_auth_password("fake-application-password")
        db.add(mb)
        user = db.query(database.User).first()
        original_settings = dict(user.settings or {})
        user.settings = {
            **original_settings,
            "agent_policy": {"allow_send": False, "allow_sync": False, "allowed_addresses": []},
        }
        db.commit()
        mb_id = mb.id

    try:
        # allow_sync=False blocks explicit /sync and skips remote IMAP triggers on Agent reads.
        denied_sync = agent.post(f"/api/external-mailboxes/{mb_id}/sync", headers=hdrs)
        assert denied_sync.status_code == 403

        with patch.object(main, "sync_target_external_mailboxes_for_agent", side_effect=AssertionError("sync disabled")):
            ok_read = agent.get("/api/agent/code?address=syncpol@gmail.com", headers=hdrs)
            assert ok_read.status_code == 200

        # Read-only allow_send=False with allow_sync=True can trigger targeted sync cleanly.
        with database.SessionLocal() as db:
            user = db.query(database.User).first()
            user.settings = {
                **original_settings,
                "agent_policy": {"allow_send": False, "allow_sync": True, "allowed_addresses": ["syncpol@gmail.com"]},
            }
            db.commit()

        with patch.object(main, "sync_single_external_mailbox", return_value=0) as mock_sync:
            allowed_sync = agent.post(f"/api/external-mailboxes/{mb_id}/sync", headers=hdrs)
            assert allowed_sync.status_code == 200
            assert mock_sync.call_count == 1
    finally:
        with database.SessionLocal() as db:
            user = db.query(database.User).first()
            user.settings = original_settings
            db.commit()


def test_deleting_default_and_custom_mailbox_labels_never_resurrects_or_retags():
    client = _admin_client()

    # 1. Custom label creation & deletion persists across full Maildir syncs.
    created = client.post(
        "/api/mailbox-labels",
        headers=fixtures.CSRF_HEADERS,
        json={"name": "ceshi", "description": "", "color": "#C84B31"},
    )
    assert created.status_code == 200
    ceshi_id = created.json()["id"]

    del_custom = client.delete(f"/api/mailbox-labels/{ceshi_id}", headers=fixtures.CSRF_HEADERS)
    assert del_custom.status_code == 200
    main._last_sync_ts = 0.0
    after_custom = client.get("/api/mailbox-labels").json()
    assert all(lbl["name"] != "ceshi" for lbl in after_custom)

    # 2. Deleting a built-in default label (even one containing local mailboxes) must NOT resurrect
    #    the deleted label or forcibly re-tag those mailboxes on subsequent syncs.
    with database.SessionLocal() as db:
        saved_labels = [
            {
                "name": l.name,
                "description": l.description,
                "icon": l.icon,
                "color": l.color,
                "sort_order": l.sort_order,
                "mb_ids": [m.id for m in l.mailboxes],
            }
            for l in db.query(database.MailboxLabel).all()
        ]

    try:
        labels_now = client.get("/api/mailbox-labels").json()
        core_lbl = next((l for l in labels_now if l["name"] in ("常用邮箱", "核心日常与管理")), None)
        alert_lbl = next((l for l in labels_now if l["name"] in ("服务通知", "监控与运维告警")), None)
        assert core_lbl is not None and alert_lbl is not None
        core_name = core_lbl["name"]
        alert_name = alert_lbl["name"]

        # Ensure a local mailbox in Maildir belongs ONLY to default core label before deleting that group.
        local_dir = os.path.join(fixtures._VMAIL_DIR, "policytest.org", "grpdelcheck", "Maildir", "new")
        os.makedirs(local_dir, exist_ok=True)
        with database.SessionLocal() as db:
            main.sync_maildir_to_db(db, force=True, sync_external=False)
            local_mb = db.query(database.Mailbox).filter_by(address="grpdelcheck@policytest.org").first()
            assert local_mb is not None
            local_mb_id = local_mb.id
            assert any(l.id == core_lbl["id"] for l in local_mb.labels)

        del_core = client.delete(f"/api/mailbox-labels/{core_lbl['id']}", headers=fixtures.CSRF_HEADERS)
        assert del_core.status_code == 200
        del_alert = client.delete(f"/api/mailbox-labels/{alert_lbl['id']}", headers=fixtures.CSRF_HEADERS)
        assert del_alert.status_code == 200

        # Force full Maildir sync immediately (simulating >2s elapsed before UI refetch).
        main._last_sync_ts = 0.0
        labels_after = client.get("/api/mailbox-labels").json()
        after_names = {l["name"] for l in labels_after}
        assert core_name not in after_names
        assert alert_name not in after_names

        main._last_sync_ts = 0.0
        grouped = client.get("/api/mailboxes/grouped?mode=tags").json()
        group_names = [g["name"] for g in grouped["groups"]]
        assert core_name not in group_names
        assert alert_name not in group_names

        unassigned_grp = next((g for g in grouped["groups"] if g["label_id"] == 0), None)
        assert unassigned_grp is not None
        assert unassigned_grp["name"] == "未分组"
        assert any(m["id"] == local_mb_id for m in unassigned_grp["mailboxes"])

        # 3. Explicitly unassigning all groups from an existing local mailbox also sticks across syncs.
        ai_lbl = next((l for l in labels_after if l["name"] in ("自动化", "AI Agent 自动化")), None)
        if ai_lbl:
            assert client.patch(
                f"/api/mailboxes/{local_mb_id}/metadata",
                headers=fixtures.CSRF_HEADERS,
                json={"label_ids": [ai_lbl["id"]]},
            ).status_code == 200
            assert client.patch(
                f"/api/mailboxes/{local_mb_id}/metadata",
                headers=fixtures.CSRF_HEADERS,
                json={"label_ids": []},
            ).status_code == 200
            with database.SessionLocal() as db:
                main.sync_maildir_to_db(db, force=True, sync_external=False)
                refreshed = db.get(database.Mailbox, local_mb_id)
                assert refreshed.labels == []
    finally:
        with database.SessionLocal() as db:
            existing_by_name = {l.name: l for l in db.query(database.MailboxLabel).all()}
            for item in saved_labels:
                lbl = existing_by_name.get(item["name"])
                if not lbl:
                    user = db.query(database.User).first()
                    lbl = database.MailboxLabel(
                        user_id=user.id,
                        name=item["name"],
                        description=item["description"],
                        icon=item["icon"],
                        color=item["color"],
                        sort_order=item["sort_order"],
                    )
                    db.add(lbl)
                    db.flush()
                    existing_by_name[item["name"]] = lbl
                existing_mbs = {
                    r[0]
                    for r in db.query(database.MailboxLabelMapping.mailbox_id)
                    .filter_by(label_id=lbl.id)
                    .all()
                }
                for mid in item["mb_ids"]:
                    if mid not in existing_mbs and db.get(database.Mailbox, mid):
                        db.add(database.MailboxLabelMapping(mailbox_id=mid, label_id=lbl.id))
            db.commit()


def test_outbound_mail_includes_rfc5322_date_msgid_and_display_name():
    client = _admin_client()
    captured = {}

    class DummySMTP:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def send_message(self, msg, from_addr=None, to_addrs=None):
            captured["msg"] = msg
            captured["from_addr"] = from_addr
            captured["to_addrs"] = to_addrs

    with database.SessionLocal() as db:
        dom = db.query(database.Domain).filter_by(name="policytest.org").first()
        mb = db.query(database.Mailbox).filter_by(address="alex@policytest.org").first()
        if not mb:
            mb = database.Mailbox(
                domain_id=dom.id,
                prefix="alex",
                address="alex@policytest.org",
                name="alex",
            )
            db.add(mb)
            db.commit()
            db.refresh(mb)
        mb_id = mb.id

    with patch.object(main.smtplib, "SMTP", DummySMTP):
        res = client.post(
            "/api/mails",
            headers=fixtures.CSRF_HEADERS,
            json={
                "mailbox_id": mb_id,
                "recipient": "Recipient <recipient@example.net>",
                "subject": "Quarterly sync notes",
                "body_text": "Hi, sharing the notes from today's meeting.",
            },
        )
        assert res.status_code == 200, res.text

    sent_msg = captured["msg"]
    assert captured["from_addr"] == "alex@policytest.org"
    assert captured["to_addrs"] == ["recipient@example.net"]
    assert sent_msg["From"] == "Alex <alex@policytest.org>"
    assert sent_msg["To"] == "Recipient <recipient@example.net>"
    assert sent_msg["Date"].endswith("+0000")
    assert sent_msg["Message-ID"].endswith("@policytest.org>")
    for part in sent_msg.walk():
        if not part.is_multipart():
            assert part["Content-Transfer-Encoding"] == "quoted-printable"


def test_mailbox_reorder_within_label_and_unassigned():
    client = _admin_client()
    lbl_res = client.post(
        "/api/mailbox-labels",
        headers=fixtures.CSRF_HEADERS,
        json={"name": "排序测试组", "description": ""},
    )
    assert lbl_res.status_code == 200
    lbl_id = lbl_res.json()["id"]

    with database.SessionLocal() as db:
        dom = db.query(database.Domain).filter_by(name="policytest.org").first()
        created_ids = []
        for pfx in ("ord1", "ord2", "ord3"):
            mb = db.query(database.Mailbox).filter_by(address=f"{pfx}@policytest.org").first()
            if not mb:
                mb = database.Mailbox(
                    domain_id=dom.id,
                    prefix=pfx,
                    address=f"{pfx}@policytest.org",
                    name=pfx,
                )
                db.add(mb)
                db.flush()
            created_ids.append(mb.id)
        db.commit()

    try:
        # 1. Unassigned reorder (label_id = 0)
        for mid in created_ids:
            client.patch(f"/api/mailboxes/{mid}/metadata", headers=fixtures.CSRF_HEADERS, json={"label_ids": []})
        rev_ids = list(reversed(created_ids))
        r_unassigned = client.post(
            "/api/mailboxes/reorder",
            headers=fixtures.CSRF_HEADERS,
            json={"label_id": 0, "mailbox_ids": rev_ids},
        )
        assert r_unassigned.status_code == 200
        grouped_u = client.get("/api/mailboxes/grouped?mode=tags").json()["groups"]
        u_grp = next(g for g in grouped_u if g["label_id"] == 0)
        u_subset = [m["id"] for m in u_grp["mailboxes"] if m["id"] in created_ids]
        assert u_subset == rev_ids

        # 2. Named label reorder (label_id > 0)
        for mid in created_ids:
            client.patch(f"/api/mailboxes/{mid}/metadata", headers=fixtures.CSRF_HEADERS, json={"label_ids": [lbl_id]})
        custom_order = [created_ids[1], created_ids[2], created_ids[0]]
        r_lbl = client.post(
            "/api/mailboxes/reorder",
            headers=fixtures.CSRF_HEADERS,
            json={"label_id": lbl_id, "mailbox_ids": custom_order},
        )
        assert r_lbl.status_code == 200
        grouped_l = client.get("/api/mailboxes/grouped?mode=tags").json()["groups"]
        l_grp = next(g for g in grouped_l if g["label_id"] == lbl_id)
        assert [m["id"] for m in l_grp["mailboxes"]] == custom_order
    finally:
        client.delete(f"/api/mailbox-labels/{lbl_id}", headers=fixtures.CSRF_HEADERS)


def test_domain_lifecycle_provisions_and_cleans_rfc_standard_aliases():
    client = _admin_client()
    dom_res = client.post(
        "/api/domains",
        headers=fixtures.CSRF_HEADERS,
        json={"name": "aliascheck.org", "description": "Alias lifecycle"},
    )
    assert dom_res.status_code == 200, dom_res.text
    dom_id = dom_res.json()["domain_id"]

    try:
        with open(fixtures._POSTFIX_VIRTUAL, "r", encoding="utf-8") as vf:
            virt_txt = vf.read()
        assert "postmaster@aliascheck.org admin@aliascheck.org" in virt_txt
        assert "abuse@aliascheck.org admin@aliascheck.org" in virt_txt
        assert "root@aliascheck.org admin@aliascheck.org" in virt_txt

        # Creating a dedicated postmaster@ mailbox removes the forwarding alias so its own Maildir receives mail
        pm_res = client.post(
            f"/api/domains/{dom_id}/mailboxes",
            headers=fixtures.CSRF_HEADERS,
            json={"prefix": "postmaster", "name": "Postmaster"},
        )
        assert pm_res.status_code == 200, pm_res.text
        pm_id = pm_res.json()["id"]
        with open(fixtures._POSTFIX_VIRTUAL, "r", encoding="utf-8") as vf:
            virt_mid = vf.read()
        assert "postmaster@aliascheck.org admin@aliascheck.org" not in virt_mid
        assert "abuse@aliascheck.org admin@aliascheck.org" in virt_mid

        # Deleting dedicated postmaster@ restores forwarding alias -> admin@aliascheck.org
        assert client.delete(f"/api/mailboxes/{pm_id}", headers=fixtures.CSRF_HEADERS).status_code == 200
        with open(fixtures._POSTFIX_VIRTUAL, "r", encoding="utf-8") as vf:
            virt_restored = vf.read()
        assert "postmaster@aliascheck.org admin@aliascheck.org" in virt_restored
    finally:
        assert client.delete(f"/api/domains/{dom_id}", headers=fixtures.CSRF_HEADERS).status_code == 200

    with open(fixtures._POSTFIX_VIRTUAL, "r", encoding="utf-8") as vf:
        virt_after = vf.read()
    assert "aliascheck.org" not in virt_after


def test_external_mailbox_sync_history_toggle_and_baseline():
    client = _admin_client()
    eml = EmailMessage()
    eml["From"] = "news@example.net"
    eml["To"] = "nohist-toggle@gmail.com"
    eml["Subject"] = "History toggle test"
    eml.set_content("Body text")
    raw = eml.as_bytes()

    state = {"uids": [str(i) for i in range(1, 51)], "validity": "501", "opened": 0}

    class FakeIMAP:
        def __init__(self, *args, **kwargs):
            state["opened"] += 1
        def login(self, *args): pass
        def _simple_command(self, *args): pass
        def select(self, *args, **kwargs): return ("OK", [str(len(state["uids"])).encode()])
        def response(self, code): return ("UIDVALIDITY", [state["validity"].encode()])
        def uid(self, action, *args):
            if action == "search":
                return ("OK", [b" ".join(u.encode() for u in state["uids"])])
            if action == "fetch":
                return ("OK", [(b"1 (FLAGS ())", raw)])
            raise AssertionError(action)
        def logout(self): pass

    fake_conn_res = {"inbox_total": 50, "clean_password": "app-secret-password", "message": "ok"}
    with patch.object(main, "test_external_mailbox_connection", return_value=fake_conn_res), \
         patch.object(main, "validate_external_mail_endpoint", return_value=["127.0.0.1"]), \
         patch.object(main, "SafeIMAP4_SSL", FakeIMAP):
        # 1. Default API creation has sync_history=False and pulls 0 old mails
        r_create = client.post(
            "/api/external-mailboxes",
            headers=fixtures.CSRF_HEADERS,
            json={
                "address": "nohist-toggle@gmail.com",
                "auth_password": "app-secret-password",
                "provider": "gmail",
                "name": "NoHist",
            },
        )
        assert r_create.status_code == 200, r_create.text
        body = r_create.json()
        mb_id = body["id"]
        assert body["sync_history"] is False
        assert body["synced_new_mails"] == 0

        with database.SessionLocal() as db:
            mb = db.get(database.Mailbox, mb_id)
            assert mb.sync_history is False
            assert mb.imap_min_uid == 50
            assert db.query(database.Mail).filter_by(mailbox_id=mb_id).count() == 0

            # 2. Background backfill skips sync_history=False without even opening IMAP
            opened_before = state["opened"]
            assert main.backfill_single_external_mailbox(db, mb, max_fetch=30) == 0
            assert state["opened"] == opened_before

            # 3. New arriving email (UID 51) IS synced immediately
            state["uids"].append("51")
            assert main.sync_single_external_mailbox(db, mb, max_fetch=40) == 1
            assert db.query(database.Mail).filter_by(mailbox_id=mb_id).count() == 1
            assert db.query(database.Mail).filter_by(maildir_key=f"imap:{mb_id}:501:51").first() is not None

        # 4. Updating with blank auth_password + sync_history=True reuses saved password and backfills history
        r_enable = client.post(
            "/api/external-mailboxes",
            headers=fixtures.CSRF_HEADERS,
            json={
                "address": "nohist-toggle@gmail.com",
                "auth_password": "",
                "provider": "gmail",
                "name": "NoHist Updated",
                "sync_history": True,
            },
        )
        assert r_enable.status_code == 200, r_enable.text
        assert r_enable.json()["sync_history"] is True
        assert r_enable.json()["synced_new_mails"] == 40

        # 5. Empty initial inbox with sync_history=False locks baseline at 0 so UID 1 is NOT skipped
        state["uids"] = []
        state["validity"] = "707"
        r_empty = client.post(
            "/api/external-mailboxes",
            headers=fixtures.CSRF_HEADERS,
            json={
                "address": "empty-nohist@gmail.com",
                "auth_password": "app-secret-password",
                "provider": "gmail",
                "sync_history": False,
            },
        )
        assert r_empty.status_code == 200, r_empty.text
        empty_id = r_empty.json()["id"]
        with database.SessionLocal() as db:
            empty_mb = db.get(database.Mailbox, empty_id)
            assert empty_mb.imap_min_uid == 0
            state["uids"] = ["1"]
            assert main.sync_single_external_mailbox(db, empty_mb, max_fetch=20) == 1
            assert db.query(database.Mail).filter_by(maildir_key=f"imap:{empty_id}:707:1").first() is not None


def test_bulk_mark_read_and_bulk_delete_scoped():
    client = _admin_client()
    with database.SessionLocal() as db:
        dom = db.query(database.Domain).filter_by(name="policytest.org").first()
        mb_a = database.Mailbox(domain_id=dom.id, prefix="bulka", address="bulka@policytest.org", name="Bulk A")
        mb_b = database.Mailbox(domain_id=dom.id, prefix="bulkb", address="bulkb@policytest.org", name="Bulk B")
        db.add_all([mb_a, mb_b])
        db.commit()
        db.refresh(mb_a)
        db.refresh(mb_b)
        dom_id, mb_a_id, mb_b_id = dom.id, mb_a.id, mb_b.id

        db.add_all([
            database.Mail(mailbox_id=mb_a_id, folder="inbox", sender="s@x.test", recipient="bulka@policytest.org", subject="Promo 1", preview="promo", body_text="promo", is_read=False),
            database.Mail(mailbox_id=mb_a_id, folder="inbox", sender="s@x.test", recipient="bulka@policytest.org", subject="Important 1", preview="keep", body_text="keep", is_read=False),
            database.Mail(mailbox_id=mb_b_id, folder="inbox", sender="s@x.test", recipient="bulkb@policytest.org", subject="Other Unread", preview="other", body_text="other", is_read=False),
        ])
        db.commit()

    # 1. Bulk mark read scoped to mb_a only
    r_read = client.post(
        "/api/mails/bulk-read",
        headers=fixtures.CSRF_HEADERS,
        json={"mailbox_id": mb_a_id, "folder": "inbox"},
    )
    assert r_read.status_code == 200, r_read.text
    assert r_read.json()["updated_count"] == 2

    with database.SessionLocal() as db:
        assert db.query(database.Mail).filter_by(mailbox_id=mb_a_id, is_read=False).count() == 0
        assert db.query(database.Mail).filter_by(mailbox_id=mb_b_id, is_read=False).count() == 1

    # 2. Bulk mark read via domain_id (exercises joined Mailbox filter on SQLite)
    r_dom_read = client.post(
        "/api/mails/bulk-read",
        headers=fixtures.CSRF_HEADERS,
        json={"domain_id": dom_id, "folder": "inbox", "search": "Other Unread"},
    )
    assert r_dom_read.status_code == 200, r_dom_read.text
    assert r_dom_read.json()["updated_count"] == 1

    # 3. Bulk delete scoped to search="Promo" moves only matching mail to trash
    r_trash = client.post(
        "/api/mails/bulk-delete",
        headers=fixtures.CSRF_HEADERS,
        json={"mailbox_id": mb_a_id, "folder": "inbox", "search": "Promo"},
    )
    assert r_trash.status_code == 200, r_trash.text
    assert r_trash.json()["deleted_count"] == 1
    assert r_trash.json()["permanent"] is False

    with database.SessionLocal() as db:
        promo = db.query(database.Mail).filter_by(mailbox_id=mb_a_id, subject="Promo 1").first()
        keep = db.query(database.Mail).filter_by(mailbox_id=mb_a_id, subject="Important 1").first()
        assert promo.folder == "trash" and promo.is_deleted is False
        assert keep.folder == "inbox" and keep.is_deleted is False

    # 4. Bulk delete in trash permanently soft-deletes only mb_a trash
    r_empty = client.post(
        "/api/mails/bulk-delete",
        headers=fixtures.CSRF_HEADERS,
        json={"mailbox_id": mb_a_id, "folder": "trash"},
    )
    assert r_empty.status_code == 200, r_empty.text
    assert r_empty.json()["deleted_count"] == 1
    assert r_empty.json()["permanent"] is True

    with database.SessionLocal() as db:
        promo = db.query(database.Mail).filter_by(mailbox_id=mb_a_id, subject="Promo 1").first()
        keep = db.query(database.Mail).filter_by(mailbox_id=mb_a_id, subject="Important 1").first()
        assert promo.is_deleted is True
        assert keep.is_deleted is False





