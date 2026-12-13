"""Mobilize pilot: Flask app. Phone screens for PMs and drivers, console for the dispatcher."""
import os
import secrets
import time
from datetime import timedelta
from functools import wraps

from flask import (Flask, Response, abort, g, jsonify, redirect, render_template, request,
                   send_from_directory, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import db as dbm
import logic
import sms
import geo

BASE = os.path.dirname(os.path.abspath(__file__))
FAILS = {}  # phone -> (count, first_fail_ts): in-memory login throttle, fine for a single-process pilot


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    os.makedirs(app.instance_path, exist_ok=True)
    secret = os.environ.get("SECRET_KEY")
    if not secret:
        path = os.path.join(app.instance_path, "secret_key")
        if os.path.exists(path):
            secret = open(path).read().strip()
        else:
            secret = secrets.token_hex(32)
            with open(path, "w") as f:
                f.write(secret)
    public = os.environ.get("PUBLIC_URL", "")
    app.config.update(
        SECRET_KEY=secret,
        DATABASE=os.environ.get("DATABASE_PATH", os.path.join(app.instance_path, "mobilize.db")),
        SMS_PROVIDER=os.environ.get("SMS_PROVIDER", "mock"),
        TWILIO_ACCOUNT_SID=os.environ.get("TWILIO_ACCOUNT_SID", ""),
        TWILIO_AUTH_TOKEN=os.environ.get("TWILIO_AUTH_TOKEN", ""),
        TWILIO_FROM=os.environ.get("TWILIO_FROM", ""),
        PUBLIC_URL=public,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=public.startswith("https://"),
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        STALE_HOURS=int(os.environ.get("STALE_HOURS", "24")),
    )
    if test_config:
        app.config.update(test_config)

    app.teardown_appcontext(dbm.close_db)
    with app.app_context():
        dbm.init_db()
        _bootstrap()

    # ------------------------------------------------------------ helpers
    def now():
        return logic.utcnow()

    def current_user():
        if hasattr(request, "_mob_user"):
            return request._mob_user
        request._mob_user = None
        uid = session.get("uid")
        if uid:
            request._mob_user = dbm.get_db().execute(
                "SELECT * FROM users WHERE id = ? AND active = 1", (uid,)).fetchone()
        return request._mob_user

    def need(*roles):
        def deco(fn):
            @wraps(fn)
            def wrapper(*a, **kw):
                u = current_user()
                if not u:
                    return jsonify(error="Please sign in."), 401
                if roles and u["role"] not in roles:
                    return jsonify(error="Not allowed."), 403
                return fn(*a, **kw)
            return wrapper
        return deco

    def body():
        return request.get_json(silent=True) or {}

    def ok(**kw):
        d = dbm.get_db()
        d.commit()
        return jsonify(ok=True, **kw)

    def fail(msg, code=400):
        dbm.get_db().rollback()
        return jsonify(ok=False, error=msg), code

    @app.before_request
    def csrf_guard():
        # Browsers can't add a custom header cross-site without a CORS preflight, so this blocks CSRF.
        if request.path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS"):
            if request.headers.get("X-Mobilize") != "1":
                return jsonify(error="Bad request."), 400

    @app.after_request
    def headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # ------------------------------------------------------------ pages
    @app.route("/")
    def home():
        u = current_user()
        if not u:
            return redirect(url_for("login_page"))
        return redirect({"dispatcher": "/dispatch", "pm": "/pm", "driver": "/driver"}[u["role"]])

    @app.route("/login")
    def login_page():
        return render_template("login.html")

    def page(role, template):
        u = current_user()
        if not u:
            return redirect(url_for("login_page"))
        if u["role"] != role:
            return redirect("/")
        return render_template(template, user=u)

    @app.route("/pm")
    def pm_page():
        return page("pm", "pm.html")

    @app.route("/driver")
    def driver_page():
        return page("driver", "driver.html")

    @app.route("/dispatch")
    def dispatch_page():
        return page("dispatcher", "dispatch.html")

    @app.route("/manifest.webmanifest")
    def manifest():
        return send_from_directory(os.path.join(BASE, "static"), "manifest.webmanifest",
                                   mimetype="application/manifest+json")

    @app.route("/sw.js")
    def service_worker():
        r = send_from_directory(os.path.join(BASE, "static"), "sw.js", mimetype="application/javascript")
        r.headers["Service-Worker-Allowed"] = "/"
        r.headers["Cache-Control"] = "no-cache"
        return r

    @app.route("/healthz")
    def healthz():
        dbm.get_db().execute("SELECT 1").fetchone()
        return "ok"

    # ------------------------------------------------------------ auth
    @app.post("/api/login")
    def api_login():
        d = body()
        phone = sms.normalize_phone(d.get("phone", ""))
        pin = str(d.get("pin", ""))
        count, first = FAILS.get(phone, (0, 0))
        if count >= 5 and time.time() - first < 900:
            return jsonify(ok=False, error="Too many tries. Wait 15 minutes."), 429
        u = dbm.get_db().execute("SELECT * FROM users WHERE phone = ? AND active = 1", (phone,)).fetchone() if phone else None
        if not u or not u["pin_hash"] or not check_password_hash(u["pin_hash"], pin):
            if time.time() - first > 900:
                count, first = 0, time.time()
            FAILS[phone] = (count + 1, first or time.time())
            return jsonify(ok=False, error="That phone number and PIN don't match."), 401
        FAILS.pop(phone, None)
        session.clear()
        session.permanent = True
        session["uid"] = u["id"]
        return jsonify(ok=True, role=u["role"], next={"dispatcher": "/dispatch", "pm": "/pm", "driver": "/driver"}[u["role"]])

    @app.post("/api/logout")
    def api_logout():
        session.clear()
        return jsonify(ok=True)

    # ------------------------------------------------------------ state
    @app.get("/api/state")
    @need()
    def api_state():
        u, d = current_user(), dbm.get_db()
        t = now()
        view = request.args.get("as") or u["role"]
        if u["role"] != "dispatcher":
            view = u["role"]
        if view == "pm":
            data = logic.pm_state(d, u, t)
        elif view == "driver":
            data = logic.driver_state(d, u, t)
        else:
            data = logic.dispatcher_state(d, u, t, app.config["STALE_HOURS"])
        d.commit()
        data["server_time"] = logic.fmt_local(t)
        return jsonify(data)

    # ------------------------------------------------------------ PM actions
    @app.post("/api/requests")
    @need("pm", "dispatcher")
    def api_request_create():
        u, d = current_user(), dbm.get_db()
        j = body()
        requester = u
        if u["role"] == "dispatcher" and j.get("requester_id"):
            requester = logic.get_user(d, int(j["requester_id"])) or u
        needed = logic.local_input_to_utc(j.get("needed_by"))
        try:
            site_id = int(j.get("site_id") or 0)
            size = float(j["min_size"]) if j.get("min_size") not in (None, "") else None
        except (TypeError, ValueError):
            return fail("Check the site and size.")
        rid, err = logic.create_request(d, requester["id"], site_id, (j.get("category") or "").lower(), size, needed,
                                        note=j.get("note"), now=now())
        if err:
            return fail(err)
        return ok(id=rid)

    @app.post("/api/requests/<int:rid>/cancel")
    @need("pm", "dispatcher")
    def api_request_cancel(rid):
        u, d = current_user(), dbm.get_db()
        req = d.execute("SELECT * FROM requests WHERE id = ?", (rid,)).fetchone()
        if not req or (u["role"] == "pm" and req["requester_id"] != u["id"]):
            return fail("Request not found.", 404)
        good, msg = logic.cancel_request(d, rid, u["id"], now())
        return ok(message=msg) if good else fail(msg)

    @app.post("/api/prompts/<int:pid>/answer")
    @need("pm", "driver", "dispatcher")
    def api_prompt_answer(pid):
        u, d = current_user(), dbm.get_db()
        j = body()
        when = logic.parse_when(j.get("when") or "", now()) if j.get("when") else None
        good, msg = logic.answer_prompt(d, pid, u, bool(j.get("yes")), when=when, now=now())
        return ok(message=msg) if good else fail(msg)

    @app.post("/api/equipment/<int:eid>/status")
    @need("pm", "dispatcher")
    def api_equipment_status(eid):
        u, d = current_user(), dbm.get_db()
        eq = logic.get_equipment(d, eid)
        if not eq:
            return fail("Machine not found.", 404)
        if u["role"] == "pm" and eq["holder_id"] != u["id"]:
            return fail("That's not your machine.", 403)
        j = body()
        status = j.get("status")
        if status not in ("available", "working", "down"):
            return fail("Pick available, working or down.")
        when = logic.parse_when(j.get("when") or "", now()) if j.get("when") else None
        logic.set_status(d, eid, status, u["id"], available_from=when, note=j.get("note") or "Updated in app", now=now())
        return ok()

    # ------------------------------------------------------------ dispatcher actions
    @app.post("/api/requests/<int:rid>/hold")
    @need("dispatcher")
    def api_hold(rid):
        good, msg = logic.hold_machine(dbm.get_db(), rid, int(body().get("equipment_id") or 0), current_user()["id"], now())
        return ok(message=msg) if good else fail(msg)

    @app.post("/api/requests/<int:rid>/release")
    @need("dispatcher")
    def api_release(rid):
        good, msg = logic.release_hold(dbm.get_db(), rid, current_user()["id"], now())
        return ok(message=msg) if good else fail(msg)

    @app.post("/api/requests/<int:rid>/wait")
    @need("dispatcher")
    def api_wait(rid):
        good, msg = logic.wait_request(dbm.get_db(), rid, current_user()["id"], now())
        return ok(message=msg) if good else fail(msg)

    @app.post("/api/requests/<int:rid>/dispatch")
    @need("dispatcher")
    def api_dispatch(rid):
        j = body()
        good, msg, run_id = logic.dispatch(dbm.get_db(), rid, int(j.get("driver_id") or 0), current_user()["id"],
                                           rig=j.get("rig"), now=now())
        return ok(message=msg, run_id=run_id) if good else fail(msg)

    @app.post("/api/runs/<int:run_id>/cancel")
    @need("dispatcher")
    def api_run_cancel(run_id):
        good, msg = logic.cancel_run(dbm.get_db(), run_id, current_user()["id"], now())
        return ok(message=msg) if good else fail(msg)

    @app.post("/api/runs/<int:run_id>/<action>")
    @need("driver", "dispatcher")
    def api_run_action(run_id, action):
        good, msg = logic.driver_action(dbm.get_db(), run_id, current_user(), action, now())
        return ok(message=msg) if good else fail(msg)

    @app.post("/api/equipment/<int:eid>/ask")
    @need("dispatcher")
    def api_equipment_ask(eid):
        good, detail = logic.send_availability_check(dbm.get_db(), eid, current_user()["id"], now())
        return ok(message="Asked.") if good else fail(f"Couldn't ask: {detail}")

    @app.post("/api/messages/<int:mid>/clear")
    @need("dispatcher")
    def api_message_clear(mid):
        dbm.get_db().execute("UPDATE messages SET needs_review = 0 WHERE id = ?", (mid,))
        return ok()

    @app.post("/api/dev/sms")
    @need("dispatcher")
    def api_dev_sms():
        if app.config["SMS_PROVIDER"] != "mock":
            return fail("Only available while texting is in test mode.", 403)
        j = body()
        reply = logic.handle_inbound(dbm.get_db(), j.get("from", ""), j.get("body", ""), now())
        return ok(reply=reply)

    # ------------------------------------------------------------ setup: people, sites, equipment
    def _pin():
        return f"{secrets.randbelow(900000) + 100000}"

    @app.post("/api/users")
    @need("dispatcher")
    def api_user_save():
        d, j = dbm.get_db(), body()
        name = (j.get("name") or "").strip()
        role = j.get("role")
        phone = sms.normalize_phone(j.get("phone", ""))
        if not name or role not in ("pm", "driver", "dispatcher"):
            return fail("Name and role are required.")
        if not phone:
            return fail("Enter a valid US mobile number.")
        site_id = int(j["site_id"]) if j.get("site_id") else None
        uid = j.get("id")
        if uid:
            d.execute("UPDATE users SET name=?, phone=?, role=?, site_id=?, rig=?, active=? WHERE id=?",
                      (name, phone, role, site_id, (j.get("rig") or "").strip() or None,
                       0 if j.get("active") is False else 1, int(uid)))
            return ok()
        if d.execute("SELECT 1 FROM users WHERE phone = ?", (phone,)).fetchone():
            return fail("That number is already registered.")
        pin = _pin()
        cur = d.execute("INSERT INTO users (name, phone, role, site_id, rig, pin_hash) VALUES (?,?,?,?,?,?)",
                        (name, phone, role, site_id, (j.get("rig") or "").strip() or None, generate_password_hash(pin)))
        logic.audit(d, current_user()["id"], "user_created", f"{name} ({role})")
        return ok(id=cur.lastrowid, pin=pin)

    @app.post("/api/users/<int:uid>/reset_pin")
    @need("dispatcher")
    def api_user_reset(uid):
        d = dbm.get_db()
        pin = _pin()
        d.execute("UPDATE users SET pin_hash = ? WHERE id = ?", (generate_password_hash(pin), uid))
        return ok(pin=pin)

    @app.post("/api/sites")
    @need("dispatcher")
    def api_site_save():
        d, j = dbm.get_db(), body()
        name = (j.get("name") or "").strip()
        if not name:
            return fail("Name is required.")
        kind = j.get("kind") if j.get("kind") in ("job", "yard") else "job"

        def num(v):
            try:
                return float(v)
            except (TypeError, ValueError):
                return None
        lat, lng = num(j.get("lat")), num(j.get("lng"))
        if (lat is None or lng is None) and j.get("address") and os.environ.get("GEOCODE") == "1":
            lat, lng = geocode(j["address"])
        sid = j.get("id")
        if sid:
            d.execute("UPDATE sites SET name=?, address=?, kind=?, lat=?, lng=?, active=? WHERE id=?",
                      (name, j.get("address"), kind, lat, lng, 0 if j.get("active") is False else 1, int(sid)))
            return ok()
        if d.execute("SELECT 1 FROM sites WHERE name = ?", (name,)).fetchone():
            return fail("A site with that name already exists.")
        cur = d.execute("INSERT INTO sites (name, address, kind, lat, lng) VALUES (?,?,?,?,?)",
                        (name, j.get("address"), kind, lat, lng))
        return ok(id=cur.lastrowid, located=lat is not None)

    @app.post("/api/equipment")
    @need("dispatcher")
    def api_equipment_save():
        d, j = dbm.get_db(), body()
        code = (j.get("code") or "").strip()
        cat = (j.get("category") or "").lower()
        if not code or cat not in logic.CATEGORIES:
            return fail("Code and a valid type are required.")
        try:
            size = float(j["size"]) if j.get("size") not in (None, "") else None
        except ValueError:
            return fail("Size must be a number (tons).")
        site_id = int(j["site_id"]) if j.get("site_id") else None
        holder = int(j["holder_id"]) if j.get("holder_id") else None
        own = "rental" if j.get("ownership") == "rental" else "owned"
        status = j.get("status") if j.get("status") in logic.STATUSES else "available"
        t = logic.iso(now())
        eid = j.get("id")
        if eid:
            d.execute("UPDATE equipment SET code=?, name=?, category=?, size=?, make_model=?, attachments=?, ownership=?, "
                      "site_id=?, holder_id=?, rental_vendor=?, rental_rate_day=? WHERE id=?",
                      (code, j.get("name") or code, cat, size, j.get("make_model"), j.get("attachments"), own, site_id,
                       holder, j.get("rental_vendor"), j.get("rental_rate_day") or None, int(eid)))
            return ok()
        if d.execute("SELECT 1 FROM equipment WHERE code = ?", (code,)).fetchone():
            return fail("That code already exists.")
        cur = d.execute(
            "INSERT INTO equipment (code, name, category, size, make_model, attachments, ownership, status, site_id, holder_id, "
            "available_from, status_updated_at, rental_vendor, rental_rate_day) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (code, j.get("name") or code, cat, size, j.get("make_model"), j.get("attachments"), own, status, site_id, holder,
             t if status == "available" else None, t, j.get("rental_vendor"), j.get("rental_rate_day") or None))
        return ok(id=cur.lastrowid)

    @app.post("/api/import/<kind>")
    @need("dispatcher")
    def api_import(kind):
        d = dbm.get_db()
        text = (body().get("csv") or "")
        if len(text) > 500_000:
            return fail("That file is too big.")
        if kind == "sites":
            n = logic.import_sites_csv(d, text, current_user()["id"])
            return ok(count=n, problems=[])
        if kind == "equipment":
            n, problems = logic.import_equipment_csv(d, text, current_user()["id"], now())
            return ok(count=n, problems=problems)
        return fail("Unknown import.", 404)

    # ------------------------------------------------------------ inbound texts (Twilio webhook)
    @app.post("/sms/inbound")
    def sms_inbound():
        params = request.form.to_dict()
        if app.config["SMS_PROVIDER"] == "twilio":
            url = (app.config["PUBLIC_URL"].rstrip("/") + request.path) if app.config["PUBLIC_URL"] else request.url
            if not sms.validate_twilio_signature(url, params, request.headers.get("X-Twilio-Signature", ""),
                                                 app.config["TWILIO_AUTH_TOKEN"]):
                abort(403)
        d = dbm.get_db()
        reply = logic.handle_inbound(d, params.get("From", ""), params.get("Body", ""), now())
        d.commit()
        from xml.sax.saxutils import escape
        xml = f'<?xml version="1.0" encoding="UTF-8"?><Response><Message>{escape(reply)}</Message></Response>'
        return Response(xml, mimetype="text/xml")

    return app


def geocode(address):
    """Best-effort address -> (lat, lng) using OpenStreetMap's free Nominatim. Never raises."""
    import json
    import urllib.parse
    import urllib.request
    try:
        q = urllib.parse.urlencode({"q": address, "format": "json", "limit": 1})
        req = urllib.request.Request("https://nominatim.openstreetmap.org/search?" + q,
                                     headers={"User-Agent": "mobilize-pilot/1.0"})
        with urllib.request.urlopen(req, timeout=6) as r:
            rows = json.loads(r.read().decode())
        if rows:
            return float(rows[0]["lat"]), float(rows[0]["lon"])
    except Exception:
        pass
    return None, None


def _bootstrap():
    """First start: create the first dispatcher from BOOTSTRAP_PHONE / BOOTSTRAP_PIN if there are no users."""
    d = dbm.get_db()
    if d.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        return
    phone = sms.normalize_phone(os.environ.get("BOOTSTRAP_PHONE", ""))
    pin = os.environ.get("BOOTSTRAP_PIN", "")
    if phone and len(pin) >= 6:
        d.execute("INSERT INTO users (name, phone, role, pin_hash) VALUES (?, ?, 'dispatcher', ?)",
                  (os.environ.get("BOOTSTRAP_NAME", "Dispatcher"), phone, generate_password_hash(pin)))
        d.commit()


app = None


def get_app():
    global app
    if app is None:
        app = create_app()
    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
