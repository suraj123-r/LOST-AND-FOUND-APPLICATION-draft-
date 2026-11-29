"""Shared business logic used by several route files."""
from flask import current_app

from .constants import ACTIVE_CLAIM_STATUSES, CLAIM_RETURNED
from .db import execute, query, utcnow


def set_item_status(item_id, new_status, changed_by, note=None):
    """Change an item's status AND write a status_history row. Caller must commit().
    Returns True if the status actually changed."""
    row = query("SELECT status FROM items WHERE id = ?", (item_id,), one=True)
    if row is None or row["status"] == new_status:
        return False
    now = utcnow()
    execute("UPDATE items SET status = ?, updated_at = ? WHERE id = ?", (new_status, now, item_id), commit=False)
    execute(
        "INSERT INTO status_history (item_id, old_status, new_status, changed_by, note, created_at) VALUES (?,?,?,?,?,?)",
        (item_id, row["status"], new_status, changed_by, note, now),
        commit=False,
    )
    return True


def add_verification(claim_id, verifier_id, role, decision, note=None):
    execute(
        "INSERT INTO verification_records (claim_id, verifier_id, verifier_role, decision, note, created_at) VALUES (?,?,?,?,?,?)",
        (claim_id, verifier_id, role, decision, note, utcnow()),
        commit=False,
    )


def log_admin(admin_id, action, target_type=None, target_id=None, details=None):
    execute(
        "INSERT INTO admin_activity (admin_id, action, target_type, target_id, details, created_at) VALUES (?,?,?,?,?,?)",
        (admin_id, action, target_type, target_id, details, utcnow()),
        commit=False,
    )


def active_claim_count(item_id):
    marks = ",".join("?" * len(ACTIVE_CLAIM_STATUSES))
    row = query(
        f"SELECT COUNT(*) AS n FROM claims WHERE item_id = ? AND status IN ({marks})",
        (item_id, *ACTIVE_CLAIM_STATUSES), one=True,
    )
    return row["n"]


def can_view_item(item, user):
    """Hidden (moderated) items are visible only to their owner and to admins."""
    if item is None:
        return False
    if not item["is_hidden"]:
        return True
    return user is not None and (user["id"] == item["user_id"] or user["role"] == "admin")


def feedback_eligible_claim(item_id, user_id):
    """The returned claim that lets this user leave feedback on this item, or None.
    Allowed: the item's reporter, or the claimant whose claim was marked Returned."""
    claim = query(
        "SELECT c.*, i.user_id AS owner_id FROM claims c JOIN items i ON i.id = c.item_id "
        "WHERE c.item_id = ? AND c.status = ?", (item_id, CLAIM_RETURNED), one=True,
    )
    if claim and user_id in (claim["claimant_id"], claim["owner_id"]):
        return claim
    return None


def average_rating():
    """(average, count). The average is None until enough genuine feedback exists."""
    row = query("SELECT AVG(rating) AS avg, COUNT(*) AS n FROM feedback", one=True)
    n = row["n"]
    if n >= current_app.config["MIN_FEEDBACK_FOR_AVERAGE"]:
        return round(row["avg"], 1), n
    return None, n
