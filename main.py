"""Home page, user dashboard, application status and notifications."""
from flask import Blueprint, flash, g, redirect, render_template, url_for

from ..constants import CLAIM_PENDING_FINDER
from ..db import execute, query
from ..security import login_required
from ..services import average_rating

bp = Blueprint("main", __name__)


@bp.route("/")
def home():
    stats = {
        "lost": query("SELECT COUNT(*) n FROM items WHERE report_type='lost' AND is_hidden=0", one=True)["n"],
        "found": query("SELECT COUNT(*) n FROM items WHERE report_type='found' AND is_hidden=0", one=True)["n"],
        "returned": query("SELECT COUNT(*) n FROM items WHERE status='Item Returned'", one=True)["n"],
    }
    avg, count = average_rating()
    return render_template("home.html", stats=stats, avg_rating=avg, rating_count=count)


@bp.route("/dashboard")
@login_required
def dashboard():
    uid = g.user["id"]
    counts = query("SELECT status, COUNT(*) n FROM items WHERE user_id = ? GROUP BY status", (uid,))
    summary = {r["status"]: r["n"] for r in counts}
    total = sum(summary.values())
    recent = query(
        "SELECT i.*, u.full_name AS reporter_name FROM items i JOIN users u ON u.id = i.user_id "
        "WHERE i.is_hidden = 0 ORDER BY i.created_at DESC, i.id DESC LIMIT 6")
    notifications = query(
        "SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 5", (uid,))
    waiting = query(
        "SELECT COUNT(*) n FROM claims c JOIN items i ON i.id = c.item_id "
        "WHERE i.user_id = ? AND c.status = ?", (uid, CLAIM_PENDING_FINDER), one=True)["n"]
    return render_template("dashboard.html", summary=summary, total=total, recent=recent,
                           notifications=notifications, waiting=waiting)


@bp.route("/status")
@login_required
def status():
    uid = g.user["id"]
    items = query("SELECT * FROM items WHERE user_id = ? ORDER BY created_at DESC, id DESC", (uid,))
    history = {}
    for h in query(
        "SELECT h.* FROM status_history h JOIN items i ON i.id = h.item_id "
        "WHERE i.user_id = ? ORDER BY h.id", (uid,)):
        history.setdefault(h["item_id"], []).append(h)
    my_claims = query(
        "SELECT c.*, i.title, i.report_type FROM claims c JOIN items i ON i.id = c.item_id "
        "WHERE c.claimant_id = ? ORDER BY c.id DESC", (uid,))
    received = query(
        "SELECT c.*, i.title, i.report_type FROM claims c JOIN items i ON i.id = c.item_id "
        "WHERE i.user_id = ? ORDER BY c.id DESC", (uid,))
    return render_template("status.html", items=items, history=history,
                           my_claims=my_claims, received=received)


@bp.route("/notifications")
@login_required
def notifications():
    rows = query("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 100", (g.user["id"],))
    return render_template("notifications.html", notifications=rows)


@bp.route("/notifications/read", methods=["POST"])
@login_required
def mark_read():
    execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (g.user["id"],))
    flash("All notifications marked as read.", "success")
    return redirect(url_for("main.notifications"))
