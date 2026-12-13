"""Load a sample Chicago-area company so you can try the app. Demo data only: do not use on a real deployment.

    python seed.py            # adds sample data to an empty database and prints each person's PIN
    python seed.py --reset    # wipes the database first
"""
import os
import secrets
import sys
from datetime import timedelta

from werkzeug.security import generate_password_hash

import logic

SITES = [
    ("Main Yard, Carol Stream", "yard", 41.91, -88.13), ("Second Yard, Hammond, IN", "yard", 41.62, -87.50),
    ("I-55 Bolingbrook Widening", "job", 41.70, -88.08), ("Naperville Water Main Ph. 2", "job", 41.77, -88.15),
    ("Cicero Storm Sewer", "job", 41.845, -87.75), ("Evanston Retaining Wall", "job", 42.045, -87.69),
    ("Schaumburg Site Prep", "job", 42.03, -88.08), ("Joliet Arsenal Road", "job", 41.46, -88.17),
]
# name, phone, role, usual site, rig
PEOPLE = [
    ("Maria (Dispatch)", "3125550100", "dispatcher", None, None),
    ("Dana", "3125550142", "pm", "I-55 Bolingbrook Widening", None),
    ("Carlos", "7085550167", "pm", "Evanston Retaining Wall", None),
    ("Tessa", "6305550119", "pm", "Schaumburg Site Prep", None),
    ("Jake", "6305550131", "driver", None, "T-22 + lowboy"),
    ("Luis", "6305550144", "driver", None, "T-18 + lowboy"),
    ("Pat", "7085550155", "driver", None, "Flatbed 3"),
]
# code, name, category, size, make/model, site, status, holder, hours until free (None=now)
EQUIP = [
    ("EX-128", "Liebherr R 936", "excavator", 36, "R 936", "Main Yard, Carol Stream", "available", None, None),
    ("EX-204", "Liebherr R 936", "excavator", 36, "R 936", "Cicero Storm Sewer", "working", "Carlos", 52),
    ("EX-311", "Liebherr R 934", "excavator", 35, "R 934", "Naperville Water Main Ph. 2", "working", "Dana", 30),
    ("EX-072", "Liebherr R 920", "excavator", 22, "R 920", "Second Yard, Hammond, IN", "available", None, None),
    ("DZ-061", "Liebherr PR 726", "dozer", 22, "PR 726", "Main Yard, Carol Stream", "available", None, None),
    ("DZ-088", "Liebherr PR 746", "dozer", 40, "PR 746", "Second Yard, Hammond, IN", "available", None, None),
    ("LD-040", "Liebherr L 550", "wheel loader", 20, "L 550", "Joliet Arsenal Road", "working", "Tessa", 20),
    ("LD-052", "Liebherr L 538", "wheel loader", 14, "L 538", "Main Yard, Carol Stream", "available", None, None),
    ("SS-210", "Bobcat T76", "skid steer", 4, "T76", "Main Yard, Carol Stream", "available", None, None),
    ("SS-215", "Kubota SVL97", "skid steer", 4, "SVL97", "Evanston Retaining Wall", "working", "Carlos", 72),
    ("RL-301", "CAT CS56", "roller", 12, "CS56", "I-55 Bolingbrook Widening", "working", "Dana", 100),
    ("RL-305", "Hamm HD 110", "roller", 11, "HD 110", "Second Yard, Hammond, IN", "available", None, None),
]


def seed(db, now=None):
    now = now or logic.utcnow()
    for name, kind, lat, lng in SITES:
        db.execute("INSERT OR IGNORE INTO sites (name, kind, lat, lng) VALUES (?,?,?,?)", (name, kind, lat, lng))
    site = {r["name"]: r["id"] for r in db.execute("SELECT id, name FROM sites")}
    pins = []
    for name, phone, role, usual, rig in PEOPLE:
        pin = f"{secrets.randbelow(900000) + 100000}"
        db.execute("INSERT OR IGNORE INTO users (name, phone, role, site_id, rig, pin_hash) VALUES (?,?,?,?,?,?)",
                   (name, "+1" + phone, role, site.get(usual), rig, generate_password_hash(pin)))
        pins.append((name, role, "+1" + phone, pin))
    holder = {r["name"]: r["id"] for r in db.execute("SELECT id, name FROM users")}
    for code, name, cat, size, mm, where, status, who, hrs in EQUIP:
        free = (now + timedelta(hours=hrs)) if hrs else (now if status == "available" else None)
        db.execute(
            "INSERT OR IGNORE INTO equipment (code, name, category, size, make_model, status, site_id, holder_id, "
            "available_from, status_updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (code, name, cat, size, mm, status, site[where], holder.get(who), logic.iso(free) if free else None, logic.iso(now)))
    db.commit()
    return pins


if __name__ == "__main__":
    from app import create_app
    import db as dbm
    if "--reset" in sys.argv:
        path = os.environ.get("DATABASE_PATH") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "instance", "mobilize.db")
        for suffix in ("", "-wal", "-shm"):
            if os.path.exists(path + suffix):
                os.remove(path + suffix)
    application = create_app()
    with application.app_context():
        rows = seed(dbm.get_db())
    print("Sample company loaded. Sign in with phone + PIN (demo data only):")
    for name, role, phone, pin in rows:
        print(f"  {role:<11} {name:<18} {phone}   PIN {pin}")
