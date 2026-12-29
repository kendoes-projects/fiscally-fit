"""Sign-in safety, two-step login, field encryption and the AI privacy filter."""
import json
import re
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app import ai, fieldcrypt, security, signin, twofactor
from app.models import Transaction, User
from app.privacy import Mask

PW = "a-long-test-password"


@pytest.fixture
def person(db):
    """A throwaway user, so changing sign-in settings doesn't affect the other tests."""
    name = f"pat{int(time.time() * 1000) % 10**8}"
    u = User(username=name, display_name="Pat", password_hash=security.hash_password(PW), is_admin=False, active=True)
    db.add(u)
    db.commit()
    return name


def _login(app, name, ua="Mozilla/5.0 (Windows NT 10.0) Chrome/120"):
    c = TestClient(app, headers={"user-agent": ua})
    assert c.post("/api/auth/login", json={"username": name, "password": PW}).status_code == 200
    return c


def test_wrong_password_and_history(app, person):
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": person, "password": "nope"}).status_code == 401
    a = _login(app, person)
    _login(app, person, ua="Mozilla/5.0 (iPhone; CPU iPhone OS 17) Safari/604")
    hist = a.get("/api/auth/security").json()["history"]
    assert any(not h["ok"] and h["note"] == "wrong password" for h in hist)
    assert any(h["note"] == "new device" for h in hist)


def test_idle_sign_out_pin_lock_and_sign_out_everywhere(app, person, monkeypatch):
    clock = {"t": time.time()}
    monkeypatch.setattr(signin.time, "time", lambda: clock["t"])
    a, b = _login(app, person), _login(app, person, ua="Mozilla/5.0 (iPhone) Safari/604")
    a.put("/api/auth/security", json={"idle_minutes": 60})
    clock["t"] += 61 * 60
    assert a.get("/api/accounts").status_code == 401
    a, b = _login(app, person), _login(app, person, ua="Mozilla/5.0 (iPhone) Safari/604")
    assert a.post("/api/auth/pin", json={"password": "bad", "pin": "2468"}).status_code == 400
    p = a.post("/api/auth/pin", json={"password": PW, "pin": "2468"}).json()
    assert p["pin_set"] and p["lock_minutes"] == 5
    clock["t"] += 6 * 60
    assert a.get("/api/accounts").status_code == 423
    assert a.post("/api/auth/unlock", json={"pin": "1111"}).status_code == 400
    assert a.post("/api/auth/unlock", json={"pin": "2468"}).json()["ok"]
    assert a.get("/api/accounts").status_code == 200
    a.post("/api/auth/lock")
    for _ in range(5):
        r = a.post("/api/auth/unlock", json={"pin": "0000"})
    assert r.status_code == 401
    a = _login(app, person)
    b.post("/api/auth/unlock", json={"pin": "2468"})
    a.post("/api/auth/signout-all")
    assert a.get("/api/accounts").status_code == 200 and b.get("/api/accounts").status_code == 401


def test_a_page_refreshing_itself_doesnt_keep_you_signed_in(app, person, monkeypatch):
    clock = {"t": time.time()}
    monkeypatch.setattr(signin.time, "time", lambda: clock["t"])
    a = _login(app, person)
    a.put("/api/auth/security", json={"idle_minutes": 60})
    for _ in range(6):  # an open page, nobody there
        clock["t"] += 9 * 60
        assert a.get("/api/accounts", headers={"X-Background": "1"}).status_code == 200
    clock["t"] += 9 * 60
    assert a.get("/api/accounts", headers={"X-Background": "1"}).status_code == 401


def test_old_cookie_cant_reset_pin_tries(app, person):
    a = _login(app, person)
    a.post("/api/auth/pin", json={"password": PW, "pin": "2468"})
    a.post("/api/auth/lock")
    saved = dict(a.cookies)                      # the cookie from before any wrong PIN
    for _ in range(4):
        assert a.post("/api/auth/unlock", json={"pin": "0000"}).status_code == 400
    a.cookies.clear()
    a.cookies.update(saved)                      # replay it: the server still remembers 4 wrong tries
    assert a.post("/api/auth/unlock", json={"pin": "0000"}).status_code == 401
    a.cookies.update(saved)
    assert a.get("/api/accounts").status_code == 401   # and that old cookie is signed out


def test_password_change_signs_out_other_devices(app, person):
    a, b = _login(app, person), _login(app, person, ua="Mozilla/5.0 (iPhone) Safari/604")
    a.patch("/api/me", json={"current_password": PW, "new_password": PW + "-2"})
    assert a.get("/api/accounts").status_code == 200 and b.get("/api/accounts").status_code == 401


def test_two_step_login(app, person):
    a = _login(app, person)
    start = a.post("/api/auth/2fa/start").json()
    secret = start["secret"]
    code = twofactor._code(secret, int(time.time() // 30))
    on = a.post("/api/auth/2fa/confirm", json={"code": code}).json()
    assert on["on"] and len(on["backup_codes"]) >= 8
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": person, "password": PW}).json()["detail"] == "code_required"
    assert c.post("/api/auth/login", json={"username": person, "password": PW, "code": "000000"}).status_code == 401
    backup = on["backup_codes"][0]
    assert c.post("/api/auth/login", json={"username": person, "password": PW, "code": backup}).status_code == 200
    c2 = TestClient(app)
    assert c2.post("/api/auth/login", json={"username": person, "password": PW, "code": backup}).status_code == 401  # used up


def test_notes_are_encrypted_but_searchable(client, db):
    t = client.get("/api/transactions", params={"book": "personal", "limit": 1}).json()["items"][0]
    client.patch(f"/api/transactions/{t['id']}", json={"notes": "birthday gift for mom"})
    raw = db.execute(text("select notes from transactions where id = :i"), {"i": t["id"]}).scalar()
    assert raw.startswith("enc1:") and "birthday" not in raw
    found = client.get("/api/transactions", params={"book": "personal", "q": "birthday", "limit": 50}).json()["items"]
    assert any(x["id"] == t["id"] and x["notes"] == "birthday gift for mom" for x in found)


def test_encryption_is_randomized_and_old_rows_get_sealed(db):
    a = fieldcrypt.EncryptedText().process_bind_param("same", None)
    assert a != fieldcrypt.EncryptedText().process_bind_param("same", None)
    tid = db.scalar(select(Transaction.id).limit(1))
    db.execute(text("update transactions set notes = 'plain old note' where id = :i"), {"i": tid})
    db.commit()
    from app import db as dbmod
    done = fieldcrypt.encrypt_existing(dbmod.engine)
    assert done.get("transactions.notes", 0) >= 1
    assert db.execute(text("select notes from transactions where id = :i"), {"i": tid}).scalar().startswith("enc1:")


def test_privacy_mask_round_trip():
    m = Mask(names=["Alex Rivera", "Alex", "Sam"], accounts=[("Rewards Card ••4417", "credit card")], words=["Springfield"], factor=1.25)
    src = ("Alex and Sam split rent. Rewards Card ••4417 paid $1,200.00 on 2026-11-03.\n"
           "[12345] ZELLE TO JOHN SMITH | -$45.10 | ref 998877665 | call 508-555-0142, jane@ex.com, 12 Main St, Springfield, "
           "card ending 9876, change $+20.00, 15%")
    out = m.hide(src)
    for secret in ["Alex", "Sam", "4417", "1,200.00", "JOHN SMITH", "998877665", "508-555-0142", "jane@ex.com", "12 Main St",
                   "Springfield", "9876", "45.10"]:
        assert secret not in out
    assert "[12345]" in out and "2026-11-03" in out and "15%" in out and "$1,500.00" in out
    assert m.show(out) == src
    d = json.loads(m.show_json(json.dumps({"fixes": [{"detail": "PERSON_C overpays", "monthly": 125.0, "confidence": 0.9, "id": 12345}]})))
    assert d["fixes"][0]["monthly"] == 100.0 and d["fixes"][0]["id"] == 12345 and d["fixes"][0]["confidence"] == 0.9


def test_privacy_filter_on_hosted_model(client, monkeypatch):
    seen = {}

    def fake(db, system, user, schema=None, images=None, client=None, timeout=None):
        seen["text"] = system + user
        return "PERSON_A spent $100.00 more."

    monkeypatch.setattr(ai, "_cloud_chat", fake)
    monkeypatch.setattr(ai, "cloud_settings", lambda db: {"ready": True, "model": "m", "provider": "anthropic", "base_url": ""})
    client.put("/api/ai/privacy", json={"mode": "cloud"})
    a = client.post("/api/ai/ask", json={"book": "personal", "question": "Did Alex and Sam split the rent fairly?", "use": "cloud"}).json()
    assert not re.search(r"\bAlex\b|\bSam\b", seen["text"])
    assert "PERSON_A" not in a["answer"]
    assert client.get("/api/ai/privacy").json()["last"]["amounts_disguised"]
    client.put("/api/ai/privacy", json={"mode": "off"})
    client.post("/api/ai/ask", json={"book": "personal", "question": "Did Alex and Sam split the rent fairly?", "use": "cloud"})
    assert "Alex" in seen["text"]
    client.put("/api/ai/privacy", json={"mode": "cloud"})


def test_other_people_cant_see_admin_jobs(client, client_sam):
    assert client.get("/api/system/jobs").status_code == 200
    assert client_sam.get("/api/system/jobs").status_code == 403
