"""Administrator dashboard. EVERY route is protected by @admin_required on the server."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from ..constants import (ACTIVE_CLAIM_STATUSES, CLAIM_ADMIN_REVIEW, CLAIM_APPROVED, CLAIM_PENDING_FINDER,
                         CLAIM_REJECTED, CLAIM_RETURNED, ITEM_STATUSES, REPORT_TYPES)
from ..db import commit, execute, query, utcnow
from ..notify import mail_configured, notify
from ..security import admin_required
from ..services import add_verification, average_rating, log_admin, set_item_status

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.route("/")
@admin_required
def dashboard():
    def count(sql):
        return query(sql, one=True)["n"]
    stats = {
        "users": count("SELECT COUNT(*) n FROM users WHERE role = 'user'"),
        "lost": count("SELECT COUNT(*) n FROM items WHERE report_type = 'lost'"),
        "found": count("SELECT COUNT(*) n FROM items WHERE report_type = 'found'"),
        "pending_claims": count("SELECT COUNT(*) n FROM claims WHERE status IN ('Pending Finder Review','Under Admin Review')"),
        "returned": count("SELECT COUNT(*) n FROM items WHERE status = 'Item Returned'"),
        "hidden": count("SELECT COUNT(*) n FROM items WHERE is_hidden = 1"),
    }
    avg, n = average_rating()
    return render_template("admin/dashboard.html", stats=stats, avg_rating=avg, rating_count=n,
                           email_configured=mail_configured())


@bp.route("/users")
@admin_required
def users():
    rows = query("SELECT u.*, (SELECT COUNT(*) FROM items i WHERE i.user_id = u.id) AS item_count "
                 "FROM users u ORDER BY u.id")
    return render_template("admin/users.html", users=rows)


@bp.route("/items")
@admin_required
def items():
    rtype = request.args.get("type", "")
    where, params = "1=1", []
    if rtype in REPORT_TYPES:
        where, params = "i.report_type = ?", [rtype]
    rows = query(f"SELECT i.*, u.full_name AS reporter_name, u.email AS reporter_email FROM items i "
                 f"JOIN users u ON u.id = i.user_id WHERE {where} ORDER BY i.id DESC", params)
    return render_template("admin/items.html", items=rows, rtype=rtype)


@bp.route("/items/<int:item_id>/status", methods=["POST"])
@admin_required
def update_status(item_id):
    item = query("SELECT * FROM items WHERE id = ?", (item_id,), one=True)
    if item is None:
        abort(404)
    new_status = request.form.get("status")
    note = request.form.get("note", "").strip()[:300]
    if new_status not in ITEM_STATUSES:
        flash("Invalid status.", "error")
    elif set_item_status(item_id, new_status, g.user["id"], note or "Updated by administrator"):
        log_admin(g.user["id"], "update_item_status", "item", item_id, f"{item['status']} -> {new_status}")
        notify(item["user_id"], f"The status of your report \"{item['title']}\" is now: {new_status}.",
               url_for("items.detail", item_id=item_id))
        commit()
        flash("Status updated.", "success")
    else:
        flash("The item already has that status.", "info")
    return redirect(request.referrer or url_for("admin.items"))


@bp.route("/items/<int:item_id>/moderate", methods=["POST"])
@admin_required
def moderate(item_id):
    """Hide (inappropriate/duplicate) or restore a report."""
    item = query("SELECT * FROM items WHERE id = ?", (item_id,), one=True)
    if item is None:
        abort(404)
    action = request.form.get("action")
    reason = request.form.get("reason", "").strip()[:300]
    if action == "hide":
        if not reason:
            flash("Please give a reason (for example: Duplicate of #12, or Inappropriate content).", "error")
            return redirect(url_for("admin.items"))
        execute("UPDATE items SET is_hidden = 1, hidden_reason = ?, updated_at = ? WHERE id = ?",
                (reason, utcnow(), item_id), commit=False)
        log_admin(g.user["id"], "hide_item", "item", item_id, reason)
        notify(item["user_id"], f"Your report \"{item['title']}\" was hidden by an administrator: {reason}",
               url_for("items.detail", item_id=item_id))
        flash("Report hidden from browsing.", "success")
    elif action == "unhide":
        execute("UPDATE items SET is_hidden = 0, hidden_reason = NULL, updated_at = ? WHERE id = ?",
                (utcnow(), item_id), commit=False)
        log_admin(g.user["id"], "unhide_item", "item", item_id)
        flash("Report restored.", "success")
    else:
        abort(400)
    commit()
    return redirect(url_for("admin.items"))


@bp.route("/claims")
@admin_required
def claims():
    rows = query(
        "SELECT c.*, i.title, i.report_type, u.full_name AS claimant_name FROM claims c "
        "JOIN items i ON i.id = c.item_id JOIN users u ON u.id = c.claimant_id ORDER BY "
        "CASE c.status WHEN 'Under Admin Review' THEN 0 WHEN 'Pending Finder Review' THEN 1 ELSE 2 END, c.id DESC")
    return render_template("admin/claims.html", claims=rows)


@bp.route("/claims/<int:claim_id>/decide", methods=["POST"])
@admin_required
def decide(claim_id):
    claim = query("SELECT * FROM claims WHERE id = ?", (claim_id,), one=True)
    if claim is None:
        abort(404)
    item = query("SELECT * FROM items WHERE id = ?", (claim["item_id"],), one=True)
    decision = request.form.get("decision")
    note = request.form.get("note", "").strip()[:500]
    back = redirect(url_for("claims.view", claim_id=claim_id))
    link = url_for("claims.view", claim_id=claim_id)
    now = utcnow()

    if decision in ("approve", "reject") and claim["status"] not in (CLAIM_PENDING_FINDER, CLAIM_ADMIN_REVIEW):
        flash("This claim has already been decided.", "error")
        return back

    if decision == "approve":
        if claim["status"] == CLAIM_PENDING_FINDER and not request.form.get("override"):
            flash("The finder has not responded yet. Tick the override box if you want to decide without their response.", "error")
            return back
        execute("UPDATE claims SET status=?, updated_at=? WHERE id=?", (CLAIM_APPROVED, now, claim_id), commit=False)
        add_verification(claim_id, g.user["id"], "admin", "approved", note or None)
        # any other open claims on the same item are closed automatically
        for other in query("SELECT * FROM claims WHERE item_id = ? AND id != ? AND status IN (?,?)",
                           (item["id"], claim_id, CLAIM_PENDING_FINDER, CLAIM_ADMIN_REVIEW)):
            execute("UPDATE claims SET status=?, rejection_reason=?, updated_at=? WHERE id=?",
                    (CLAIM_REJECTED, "Another claim for this item was approved.", now, other["id"]), commit=False)
            add_verification(other["id"], g.user["id"], "admin", "rejected", "Another claim for this item was approved.")
            notify(other["claimant_id"], f"Your claim for \"{item['title']}\" was closed because another claim was approved.",
                   url_for("claims.view", claim_id=other["id"]))
        set_item_status(item["id"], "Approved", g.user["id"], f"Claim #{claim_id} approved")
        log_admin(g.user["id"], "approve_claim", "claim", claim_id, note)
        notify(claim["claimant_id"], f"Your claim for \"{item['title']}\" was approved. Please arrange the return.", link)
        notify(item["user_id"], f"The claim on your report \"{item['title']}\" was approved. Please arrange the return.", link)
        flash("Claim approved.", "success")

    elif decision == "reject":
        if not note:
            flash("Please give a reason for rejecting the claim.", "error")
            return back
        execute("UPDATE claims SET status=?, rejection_reason=?, updated_at=? WHERE id=?",
                (CLAIM_REJECTED, note, now, claim_id), commit=False)
        add_verification(claim_id, g.user["id"], "admin", "rejected", note)
        left = query("SELECT COUNT(*) n FROM claims WHERE item_id = ? AND status IN (?,?)",
                     (item["id"], CLAIM_PENDING_FINDER, CLAIM_ADMIN_REVIEW), one=True)["n"]
        if left == 0 and item["status"] == "Verification Pending":
            set_item_status(item["id"], "Under Review", g.user["id"], f"Claim #{claim_id} rejected")
        log_admin(g.user["id"], "reject_claim", "claim", claim_id, note)
        notify(claim["claimant_id"], f"Your claim for \"{item['title']}\" was not approved. Reason: {note}", link)
        flash("Claim rejected.", "success")

    elif decision == "returned":
        if claim["status"] != CLAIM_APPROVED:
            flash("Only an approved claim can be marked as returned.", "error")
            return back
        execute("UPDATE claims SET status=?, updated_at=? WHERE id=?", (CLAIM_RETURNED, now, claim_id), commit=False)
        add_verification(claim_id, g.user["id"], "admin", "returned", note or None)
        set_item_status(item["id"], "Item Returned", g.user["id"], f"Returned (claim #{claim_id})")
        log_admin(g.user["id"], "mark_returned", "claim", claim_id, note)
        for uid in (claim["claimant_id"], item["user_id"]):
            notify(uid, f"\"{item['title']}\" has been marked as returned. You can now leave feedback.", link)
        flash("Item marked as returned.", "success")
    else:
        abort(400)
    commit()
    return back


@bp.route("/recovered")
@admin_required
def recovered():
    rows = query(
        "SELECT i.*, u.full_name AS reporter_name, c.updated_at AS returned_at, cu.full_name AS claimant_name "
        "FROM items i JOIN users u ON u.id = i.user_id "
        "LEFT JOIN claims c ON c.item_id = i.id AND c.status = 'Returned' "
        "LEFT JOIN users cu ON cu.id = c.claimant_id WHERE i.status = 'Item Returned' ORDER BY i.updated_at DESC")
    return render_template("admin/recovered.html", items=rows)


@bp.route("/feedback")
@admin_required
def feedback():
    rows = query("SELECT f.*, u.full_name AS user_name, i.title FROM feedback f "
                 "JOIN users u ON u.id = f.user_id JOIN items i ON i.id = f.item_id ORDER BY f.id DESC")
    avg, n = average_rating()
    return render_template("admin/feedback.html", feedback=rows, avg_rating=avg, rating_count=n)


@bp.route("/activity")
@admin_required
def activity():
    rows = query("SELECT a.*, u.full_name AS admin_name FROM admin_activity a "
                 "JOIN users u ON u.id = a.admin_id ORDER BY a.id DESC LIMIT 200")
    return render_template("admin/activity.html", rows=rows)
