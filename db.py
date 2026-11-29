"""Tiny database helper built on Python's standard sqlite3 module.

Every query uses "?" placeholders (parameterised queries), which prevents SQL injection.
"""
import sqlite3
from datetime import datetime, timezone, timedelta

from flask import current_app, g


def utcnow(offset_minutes=0):
    t = datetime.now(timezone.utc) + timedelta(minutes=offset_minutes)
    return t.strftime("%Y-%m-%d %H:%M:%S")


def get_db():
    """One connection per request, stored on Flask's 'g' object."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()   # uncommitted changes are rolled back automatically


def query(sql, args=(), one=False):
    cur = get_db().execute(sql, args)
    rows = cur.fetchall()
    cur.close()
    if one:
        return rows[0] if rows else None
    return rows


def execute(sql, args=(), commit=True):
    """Run INSERT/UPDATE/DELETE. Pass commit=False to group several writes,
    then call commit() once at the end so they succeed or fail together."""
    db = get_db()
    cur = db.execute(sql, args)
    if commit:
        db.commit()
    return cur.lastrowid


def commit():
    get_db().commit()


def init_db():
    db = get_db()
    with current_app.open_resource("schema.sql") as f:
        db.executescript(f.read().decode("utf-8"))
    db.commit()


def init_app(app):
    app.teardown_appcontext(close_db)
