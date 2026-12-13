"""Outbound/inbound SMS plumbing (Mobilize pilot).

Providers:
  mock   - logs the message and stores it (default; nothing leaves the machine)
  twilio - sends through Twilio's REST API (set TWILIO_* env vars)
"""
import base64
import hashlib
import hmac
import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from flask import current_app


def normalize_phone(raw):
    """Return +E.164 for US numbers, or None if it doesn't look like a phone."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 10:
        digits = "1" + digits
    if len(digits) == 11 and digits.startswith("1"):
        return "+" + digits
    if 8 <= len(digits) <= 15 and (raw or "").strip().startswith("+"):
        return "+" + digits
    return None


def _now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _twilio_send(to, body):
    cfg = current_app.config
    sid, token, sender = cfg["TWILIO_ACCOUNT_SID"], cfg["TWILIO_AUTH_TOKEN"], cfg["TWILIO_FROM"]
    if not (sid and token and sender):
        raise RuntimeError("Twilio is not configured")
    url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
    data = urllib.parse.urlencode({"To": to, "From": sender, "Body": body}).encode()
    req = urllib.request.Request(url, data=data, method="POST")
    auth = base64.b64encode(f"{sid}:{token}".encode()).decode()
    req.add_header("Authorization", f"Basic {auth}")
    with urllib.request.urlopen(req, timeout=10) as resp:
        json.loads(resp.read().decode())


def send(db, user, body, kind, equipment_id=None, request_id=None):
    """Send a text to a user row, respecting opt-out. Always logs the attempt."""
    delivery = "sent"
    phone = user["phone"] if user else None
    if not user or not phone:
        delivery = "no_phone"
    elif not user["sms_opt_in"]:
        delivery = "blocked_optout"
    else:
        try:
            if current_app.config.get("SMS_PROVIDER") == "twilio":
                _twilio_send(phone, body)
            else:
                delivery = "mock"  # logged only; nothing leaves the server
                current_app.logger.info("[SMS mock] to %s: %s", phone, body)
        except Exception as exc:  # network/provider failure must not break the workflow
            delivery = "failed: " + str(exc)[:80]
    db.execute(
        "INSERT INTO messages (ts, direction, user_id, phone, body, kind, equipment_id, request_id, delivery) "
        "VALUES (?, 'out', ?, ?, ?, ?, ?, ?, ?)",
        (_now_iso(), user["id"] if user else None, phone, body, kind, equipment_id, request_id, delivery),
    )
    return delivery


def validate_twilio_signature(url, params, signature, auth_token):
    """Verify X-Twilio-Signature for an inbound webhook."""
    base = url + "".join(k + v for k, v in sorted(params.items()))
    digest = hmac.new(auth_token.encode(), base.encode(), hashlib.sha1).digest()
    expected = base64.b64encode(digest).decode()
    return hmac.compare_digest(expected, signature or "")
