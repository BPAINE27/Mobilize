"""SQLite helpers and schema for the Mobilize pilot."""
import sqlite3

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS sites (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    address TEXT,
    kind TEXT NOT NULL DEFAULT 'job' CHECK (kind IN ('job', 'yard')),
    lat REAL,
    lng REAL,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT UNIQUE,
    role TEXT NOT NULL CHECK (role IN ('dispatcher', 'pm', 'driver')),
    sms_opt_in INTEGER NOT NULL DEFAULT 1,
    active INTEGER NOT NULL DEFAULT 1,
    pin_hash TEXT,
    site_id INTEGER REFERENCES sites(id),   -- a PM's usual job site
    rig TEXT                                  -- a driver's usual truck/trailer
);

CREATE TABLE IF NOT EXISTS equipment (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    size REAL,                                -- tons (or 0 if not meaningful)
    make_model TEXT,
    attachments TEXT,
    ownership TEXT NOT NULL DEFAULT 'owned' CHECK (ownership IN ('owned', 'rental')),
    status TEXT NOT NULL DEFAULT 'working'
        CHECK (status IN ('working', 'available', 'reserved', 'in_transit', 'down')),
    site_id INTEGER REFERENCES sites(id),
    holder_id INTEGER REFERENCES users(id),
    available_from TEXT,
    reserved_for_site_id INTEGER REFERENCES sites(id),
    reserved_for_request_id INTEGER,
    status_updated_at TEXT NOT NULL,
    status_note TEXT,
    rental_vendor TEXT,
    rental_rate_day REAL,
    rental_return_date TEXT
);

CREATE TABLE IF NOT EXISTS equipment_history (
    id INTEGER PRIMARY KEY,
    equipment_id INTEGER NOT NULL REFERENCES equipment(id),
    status TEXT NOT NULL,
    available_from TEXT,
    site_id INTEGER,
    user_id INTEGER,
    note TEXT,
    ts TEXT NOT NULL
);

-- A PM asks for a kind of machine ("excavator, 30 t or bigger"); dispatch picks the machine.
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY,
    requester_id INTEGER NOT NULL REFERENCES users(id),
    site_id INTEGER NOT NULL REFERENCES sites(id),
    category TEXT NOT NULL,
    min_size REAL,
    needed_by TEXT NOT NULL,
    duration_days INTEGER,
    note TEXT,
    equipment_id INTEGER REFERENCES equipment(id),   -- the machine being held / sent
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'asking', 'holding', 'dispatched', 'done', 'waiting', 'cancelled')),
    source TEXT NOT NULL DEFAULT 'app',
    created_at TEXT NOT NULL,
    resolved_at TEXT,
    resolved_by INTEGER,
    resolution_note TEXT
);

-- A move of one machine from one place to a job site, driven by one driver.
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    request_id INTEGER REFERENCES requests(id),
    equipment_id INTEGER NOT NULL REFERENCES equipment(id),
    from_site_id INTEGER REFERENCES sites(id),
    to_site_id INTEGER NOT NULL REFERENCES sites(id),
    driver_id INTEGER NOT NULL REFERENCES users(id),
    rig TEXT,
    depart_at TEXT NOT NULL,
    eta_at TEXT NOT NULL,
    miles REAL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'on_the_way', 'arrived', 'cancelled')),
    started_at TEXT,
    arrived_at TEXT,
    note TEXT,
    created_at TEXT NOT NULL
);

-- A yes/no question waiting on someone's phone ("is EX-072 free Thursday?").
CREATE TABLE IF NOT EXISTS prompts (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL CHECK (kind IN ('availability_check', 'request_check')),
    equipment_id INTEGER NOT NULL REFERENCES equipment(id),
    request_id INTEGER REFERENCES requests(id),
    question TEXT,
    created_at TEXT NOT NULL,
    resolved INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    ts TEXT NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('in', 'out')),
    user_id INTEGER,
    phone TEXT,
    body TEXT NOT NULL,
    kind TEXT,
    equipment_id INTEGER,
    request_id INTEGER,
    delivery TEXT,
    intent TEXT,
    needs_review INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY,
    ts TEXT NOT NULL,
    actor_id INTEGER,
    action TEXT NOT NULL,
    detail TEXT
);

CREATE INDEX IF NOT EXISTS idx_requests_status ON requests(status);
CREATE INDEX IF NOT EXISTS idx_requests_requester ON requests(requester_id);
CREATE INDEX IF NOT EXISTS idx_runs_driver ON runs(driver_id, status);
CREATE INDEX IF NOT EXISTS idx_prompts_user ON prompts(user_id, resolved);
CREATE INDEX IF NOT EXISTS idx_messages_ts ON messages(ts);
"""


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"], timeout=10)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA journal_mode = WAL")
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    db.executescript(SCHEMA)
    db.commit()
