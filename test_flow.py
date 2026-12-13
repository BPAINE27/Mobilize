import os
import sys
from datetime import timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import db as dbm  # noqa: E402
import logic  # noqa: E402
import seed as seedmod  # noqa: E402
from app import create_app  # noqa: E402


@pytest.fixture()
def env(tmp_path):
    app = create_app({"DATABASE": str(tmp_path / "t.db"), "TESTING": True})
    ctx = app.app_context()
    ctx.push()
    d = dbm.get_db()
    pins = {name: pin for name, _r, _p, pin in seedmod.seed(d)}
    yield app, d, pins
    ctx.pop()


def user(d, name):
    return d.execute("SELECT * FROM users WHERE name = ?", (name,)).fetchone()


def site(d, name):
    return d.execute("SELECT * FROM sites WHERE name = ?", (name,)).fetchone()


def tomorrow_7(now):
    local = now.astimezone(logic.TZ).date() + timedelta(days=1)
    from datetime import datetime
    return datetime(local.year, local.month, local.day, 7, 0, tzinfo=logic.TZ).astimezone(logic.utcnow().tzinfo)


def test_full_happy_path(env):
    _app, d, _ = env
    now = logic.utcnow()
    dana, maria, jake = user(d, "Dana"), user(d, "Maria (Dispatch)"), user(d, "Jake")
    rid, err = logic.create_request(d, dana["id"], site(d, "I-55 Bolingbrook Widening")["id"], "excavator", 30, tomorrow_7(now), now=now)
    assert err is None
    req = logic._req(d, rid)
    cands = logic.candidates(d, req, now)
    assert cands and cands[0]["code"] == "EX-128" and cands[0]["kind"] == "hold"   # closest free 30t+ excavator
    assert all(c["size"] >= 30 for c in cands)
    ok, _ = logic.hold_machine(d, rid, cands[0]["id"], maria["id"], now)
    assert ok
    assert d.execute("SELECT status FROM equipment WHERE code='EX-128'").fetchone()[0] == "reserved"
    ok, msg, run_id = logic.dispatch(d, rid, jake["id"], maria["id"], now=now)
    assert ok, msg
    assert d.execute("SELECT status FROM equipment WHERE code='EX-128'").fetchone()[0] == "in_transit"
    ok, _ = logic.driver_action(d, run_id, jake, "depart", now)
    assert ok
    ok, _ = logic.driver_action(d, run_id, jake, "arrive", now)
    assert ok
    eq = d.execute("SELECT * FROM equipment WHERE code='EX-128'").fetchone()
    assert eq["status"] == "working" and eq["holder_id"] == dana["id"]
    assert eq["site_id"] == site(d, "I-55 Bolingbrook Widening")["id"]
    assert d.execute("SELECT status FROM requests WHERE id=?", (rid,)).fetchone()[0] == "done"
    texts = [m["body"] for m in d.execute("SELECT * FROM messages WHERE user_id=? AND direction='out'", (dana["id"],))]
    assert any("on its way" in t for t in texts) and any("on site" in t for t in texts)


def test_ask_holder_then_yes_and_no(env):
    _app, d, _ = env
    now = logic.utcnow()
    dana, maria, carlos = user(d, "Dana"), user(d, "Maria (Dispatch)"), user(d, "Carlos")
    needed = now + timedelta(days=4)
    # a 38t excavator doesn't exist; ask for 30t+, with EX-128 taken so the busy ones surface
    d.execute("UPDATE equipment SET status='down' WHERE code='EX-128'")
    rid, _ = logic.create_request(d, dana["id"], site(d, "I-55 Bolingbrook Widening")["id"], "excavator", 30, needed, now=now)
    cands = logic.candidates(d, logic._req(d, rid), now)
    asked = [c for c in cands if c["kind"] == "ask"]
    assert asked, cands
    ex204 = next(c for c in asked if c["code"] == "EX-204")
    ok, _ = logic.hold_machine(d, rid, ex204["id"], maria["id"], now)
    assert ok and logic._req(d, rid)["status"] == "asking"
    prompt = d.execute("SELECT * FROM prompts WHERE resolved=0").fetchone()
    assert prompt["user_id"] == carlos["id"]
    # holder says NO by text
    reply = logic.handle_inbound(d, "+17085550167", "no still using it", now)
    assert "stays with you" in reply
    assert logic._req(d, rid)["status"] == "open"
    # ask again, holder says YES by text
    logic.hold_machine(d, rid, ex204["id"], maria["id"], now)
    reply = logic.handle_inbound(d, "+17085550167", "yes", now)
    assert "released" in reply.lower()
    assert logic._req(d, rid)["status"] == "holding"
    assert d.execute("SELECT status FROM equipment WHERE code='EX-204'").fetchone()[0] == "reserved"


def test_text_request_and_available(env):
    _app, d, _ = env
    now = logic.utcnow()
    reply = logic.handle_inbound(d, "+13125550142", "need an excavator 30t at Naperville tomorrow 7am", now)
    assert "Naperville" in reply
    r = d.execute("SELECT * FROM requests").fetchone()
    assert r["category"] == "excavator" and r["min_size"] == 30 and r["source"] == "sms"
    reply = logic.handle_inbound(d, "+13125550142", "EX-311 available", now)
    assert "available" in reply
    assert d.execute("SELECT status FROM equipment WHERE code='EX-311'").fetchone()[0] == "available"
    reply = logic.handle_inbound(d, "+19998887777", "hello", now)
    assert "isn't registered" in reply
    logic.handle_inbound(d, "+13125550142", "STOP", now)
    assert d.execute("SELECT sms_opt_in FROM users WHERE name='Dana'").fetchone()[0] == 0


def test_waiting_cancel_undo(env):
    _app, d, _ = env
    now = logic.utcnow()
    tessa, maria, jake = user(d, "Tessa"), user(d, "Maria (Dispatch)"), user(d, "Jake")
    rid, _ = logic.create_request(d, tessa["id"], site(d, "Schaumburg Site Prep")["id"], "dozer", 60, now + timedelta(days=2), now=now)
    assert logic.candidates(d, logic._req(d, rid), now) == []        # nothing 60t+ exists
    ok, _ = logic.wait_request(d, rid, maria["id"], now)
    assert ok and logic._req(d, rid)["status"] == "waiting"
    ok, _ = logic.cancel_request(d, rid, tessa["id"], now)
    assert ok
    # undo a dispatch
    rid2, _ = logic.create_request(d, tessa["id"], site(d, "Schaumburg Site Prep")["id"], "dozer", 30, now + timedelta(days=2), now=now)
    c = logic.candidates(d, logic._req(d, rid2), now)[0]
    logic.hold_machine(d, rid2, c["id"], maria["id"], now)
    ok, _, run_id = logic.dispatch(d, rid2, jake["id"], maria["id"], now=now)
    assert ok
    ok, _ = logic.cancel_run(d, run_id, maria["id"], now)
    assert ok and logic._req(d, rid2)["status"] == "holding"
    assert d.execute("SELECT status FROM equipment WHERE id=?", (c["id"],)).fetchone()[0] == "reserved"


def test_double_hold_blocked(env):
    _app, d, _ = env
    now = logic.utcnow()
    maria, dana, tessa = user(d, "Maria (Dispatch)"), user(d, "Dana"), user(d, "Tessa")
    needed = now + timedelta(days=2)
    r1, _ = logic.create_request(d, dana["id"], site(d, "I-55 Bolingbrook Widening")["id"], "dozer", 20, needed, now=now)
    r2, _ = logic.create_request(d, tessa["id"], site(d, "Schaumburg Site Prep")["id"], "dozer", 20, needed, now=now)
    c1 = logic.candidates(d, logic._req(d, r1), now)[0]
    assert logic.hold_machine(d, r1, c1["id"], maria["id"], now)[0]
    assert all(c["id"] != c1["id"] for c in logic.candidates(d, logic._req(d, r2), now))
    assert not logic.hold_machine(d, r2, c1["id"], maria["id"], now)[0]


def test_api_auth_and_roles(env):
    app, d, pins = env
    d.commit()
    c = app.test_client()
    H = {"X-Mobilize": "1"}
    assert c.get("/api/state").status_code == 401
    assert c.post("/api/login", json={"phone": "3125550142", "pin": "000000"}, headers=H).status_code == 401
    assert c.post("/api/login", json={"phone": "3125550142", "pin": pins["Dana"]}).status_code == 400   # no CSRF header
    r = c.post("/api/login", json={"phone": "(312) 555-0142", "pin": pins["Dana"]}, headers=H)
    assert r.status_code == 200 and r.json["next"] == "/pm"
    st = c.get("/api/state").json
    assert st["me"]["name"] == "Dana" and "equipment" not in st
    assert c.post("/api/requests/1/hold", json={"equipment_id": 1}, headers=H).status_code == 403
    # PM creates a request through the API
    r = c.post("/api/requests", json={"category": "excavator", "min_size": 30,
                                      "site_id": st["me"]["site_id"], "needed_by": "2099-01-05T07:00"}, headers=H)
    assert r.json["ok"], r.json
    # dispatcher sees it and candidates
    dc = app.test_client()
    dc.post("/api/login", json={"phone": "3125550100", "pin": pins["Maria (Dispatch)"]}, headers=H)
    ds = dc.get("/api/state").json
    mine = [q for q in ds["requests"] if q["requester"] == "Dana"]
    assert mine and mine[0]["candidates"]
    # driver can't see dispatcher data
    jc = app.test_client()
    jc.post("/api/login", json={"phone": "6305550131", "pin": pins["Jake"]}, headers=H)
    assert "runs" in jc.get("/api/state").json and "equipment" not in jc.get("/api/state").json
    assert jc.post("/api/users", json={"name": "x"}, headers=H).status_code == 403


def test_twilio_signature_and_inbound(env):
    app, d, _ = env
    d.commit()
    app.config.update(SMS_PROVIDER="twilio", TWILIO_AUTH_TOKEN="tok", PUBLIC_URL="https://example.com")
    c = app.test_client()
    assert c.post("/sms/inbound", data={"From": "+13125550142", "Body": "help"}).status_code == 403
    import base64, hashlib, hmac
    params = {"From": "+13125550142", "Body": "help"}
    base = "https://example.com/sms/inbound" + "".join(k + v for k, v in sorted(params.items()))
    sig = base64.b64encode(hmac.new(b"tok", base.encode(), hashlib.sha1).digest()).decode()
    r = c.post("/sms/inbound", data=params, headers={"X-Twilio-Signature": sig})
    assert r.status_code == 200 and b"<Message>" in r.data


def test_csv_import(env):
    _app, d, _ = env
    n, problems = logic.import_equipment_csv(
        d, "code,name,category,size,site,status\nEX-900,Liebherr R 946,excavator,45,\"Main Yard, Carol Stream\",available\n"
           "XX-1,Mystery,unicorn,1,,available\n", 1)
    assert n == 1 and problems
    row = d.execute("SELECT e.*, s.name AS sn FROM equipment e LEFT JOIN sites s ON s.id = e.site_id WHERE code='EX-900'").fetchone()
    assert row["sn"] == "Main Yard, Carol Stream" and row["size"] == 45
