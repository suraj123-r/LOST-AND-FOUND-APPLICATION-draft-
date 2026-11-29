"""Ownership claims, the finder's response, withdrawing a claim, and feedback.

Three-party verification:
  1. CLAIMANT submits a claim with private identifying details.
  2. FINDER (the person who reported the item) says whether the details match.
  3. ADMIN reviews both sides and records the final decision (see routes/admin.py).
"""
import sqlite3

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from ..constants import (ACTIVE_CLAIM_STATUSES, CLAIM_ADMIN_REVIEW, CLAIM_PENDING_FINDER,
                         CLAIM_WITHDRAWN, UNCLAIMABLE_ITEM_STATUSES)
from ..db import commit, execute, query, utcnow
from ..notify import notify, notify_admins
from ..security import login_required
from ..services import (active_claim_count, add_verification, can_view_item,
                        feedback_eligible_claim, set_item_status)

bp = Blueprint("claims", __name__)


def _load_item(item_id):
    item = query("SELECT i.*, u.full_name AS reporter_name FROM items i JOIN users u ON u.id = i.user_id "
                 "WHERE i.id = ?", (item_id,), one=True)
    if item is None:
        abort(404)
    return item


@bp.route("/items/<int:item_id>/claim", methods=["GET", "POST"])
@login_required
def new_claim(item_id):
    item = _load_item(item_id)
    if not can_view_item(item, g.user) or item["is_hidden"]:
        abort(404)
    if item["user_id"] == g.user["id"]:
        flash("You cannot claim your own report.", "error")
        return redirect(url_for("items.detail", item_id=item_id))
    if item["status"] in UNCLAIMABLE_ITEM_STATUSES:
        flash("This item is no longer open for claims.", "error")
        return redirect(url_for("items.detail", item_id=item_id))

    claim_type = "ownership" if item["report_type"] == "found" else "found_report"
    details = ""
    if request.method == "POST":
        details = request.form.get("details", "").strip()
        if not 20 <= len(details) <= 1000:
            flash("Please give between 20 and 1000 characters of identifying details.", "error")
            return render_template("claim_form.html", item=item, claim_type=claim_type, details=details), 400
        now = utcnow()
        try:
            claim_id = execute(
                "INSERT INTO claims (item_id, claimant_id, claim_type, details, status, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (item_id, g.user["id"], claim_type, details, CLAIM_PENDING_FINDER, now, now), commit=False)
        except sqlite3.IntegrityError:
            flash("You already have an open claim on this item.", "error")
            return redirect(url_for("items.detail", item_id=item_id))
        if item["status"] in ("Submitted", "Under Review", "Potential Match Found"):
            set_item_status(item_id, "Verification Pending", g.user["id"], f"Claim #{claim_id} submitted")
        link = url_for("claims.view", claim_id=claim_id)
        notify(item["user_id"], f"A new claim was submitted for your report \"{item['title']}\". Please review it.", link)
        notify(g.user["id"], f"Your claim for \"{item['title']}\" was submitted and is waiting for verification.", link)
        notify_admins(f"New claim #{claim_id} submitted for \"{item['title']}\".", link)
        commit()
        flash("Your claim was submitted. You will be notified as it progresses.", "success")
        return redirect(link)
    return render_template("claim_form.html", item=item, claim_type=claim_type, details=details)


@bp.route("/claims/<int:claim_id>")
@login_required
def view(claim_id):
    claim = query(
        "SELECT c.*, u.full_name AS claimant_name FROM claims c JOIN users u ON u.id = c.claimant_id WHERE c.id = ?",
        (claim_id,), one=True)
    if claim is None:
        abort(404)
    item = _load_item(claim["item_id"])
    is_claimant = claim["claimant_id"] == g.user["id"]
    is_finder = item["user_id"] == g.user["id"]
    is_admin = g.user["role"] == "admin"
    if not (is_claimant or is_finder or is_admin):
        abort(403)      # nobody else may see a claim (it contains private details)
    records = query(
        "SELECT v.*, u.full_name AS verifier_name FROM verification_records v JOIN users u ON u.id = v.verifier_id "
        "WHERE v.claim_id = ? ORDER BY v.id", (claim_id,))
    already_rated = query("SELECT id FROM feedback WHERE item_id = ? AND user_id = ?",
                          (item["id"], g.user["id"]), one=True)
    can_rate = bool(feedback_eligible_claim(item["id"], g.user["id"])) and not already_rated
    return render_template("claim_detail.html", claim=claim, item=item, records=records,
                           is_claimant=is_claimant, is_finder=is_finder, is_admin=is_admin,
                           can_rate=can_rate, already_rated=already_rated)


@bp.route("/claims/<int:claim_id>/respond", methods=["POST"])
@login_required
def respond(claim_id):
    claim = query("SELECT * FROM claims WHERE id = ?", (claim_id,), one=True)
    if claim is None:
        abort(404)
    item = _load_item(claim["item_id"])
    if item["user_id"] != g.user["id"]:
        abort(403)                       # only the finder / reporter of the item may respond
    if claim["status"] != CLAIM_PENDING_FINDER:
        flash("This claim is not waiting for your response.", "error")
        return redirect(url_for("claims.view", claim_id=claim_id))
    decision = request.form.get("decision")
    note = request.form.get("note", "").strip()
    if decision not in ("confirmed", "disputed") or len(note) > 500 or (decision == "disputed" and not note):
        flash("Please choose an option. If the details do not match, add a short explanation (max 500 characters).", "error")
        return redirect(url_for("claims.view", claim_id=claim_id))
    execute("UPDATE claims SET finder_response=?, finder_note=?, status=?, updated_at=? WHERE id=?",
            (decision, note or None, CLAIM_ADMIN_REVIEW, utcnow(), claim_id), commit=False)
    add_verification(claim_id, g.user["id"], "finder", decision, note or None)
    link = url_for("claims.view", claim_id=claim_id)
    word = "matches" if decision == "confirmed" else "does not match"
    notify(claim["claimant_id"], f"The person who reported \"{item['title']}\" has responded. Your claim is now with the administrator.", link)
    notify_admins(f"Claim #{claim_id} is ready for review: the reporter says the details {word}.", link)
    commit()
    flash("Your response was recorded and sent to the administrator.", "success")
    return redirect(link)


@bp.route("/claims/<int:claim_id>/withdraw", methods=["POST"])
@login_required
def withdraw(claim_id):
    claim = query("SELECT * FROM claims WHERE id = ?", (claim_id,), one=True)
    if claim is None:
        abort(404)
    if claim["claimant_id"] != g.user["id"]:
        abort(403)
    if claim["status"] not in (CLAIM_PENDING_FINDER, CLAIM_ADMIN_REVIEW):
        flash("This claim can no longer be withdrawn.", "error")
        return redirect(url_for("claims.view", claim_id=claim_id))
    execute("UPDATE claims SET status=?, updated_at=? WHERE id=?", (CLAIM_WITHDRAWN, utcnow(), claim_id), commit=False)
    item = query("SELECT * FROM items WHERE id = ?", (claim["item_id"],), one=True)
    if item["status"] == "Verification Pending" and active_claim_count(claim["item_id"]) == 0:
        set_item_status(item["id"], "Under Review", g.user["id"], f"Claim #{claim_id} withdrawn")
    commit()
    flash("Your claim was withdrawn.", "success")
    return redirect(url_for("main.status"))


@bp.route("/items/<int:item_id>/feedback", methods=["POST"])
@login_required
def feedback(item_id):
    claim = feedback_eligible_claim(item_id, g.user["id"])
    if claim is None:
        abort(403)       # only the two people involved in a completed return may rate it
    try:
        rating = int(request.form.get("rating", ""))
    except ValueError:
        rating = 0
    comment = request.form.get("comment", "").strip()
    if not 1 <= rating <= 5 or len(comment) > 500:
        flash("Please choose a rating from 1 to 5 (comment up to 500 characters).", "error")
        return redirect(url_for("claims.view", claim_id=claim["id"]))
    try:
        execute("INSERT INTO feedback (item_id, user_id, rating, comment, created_at) VALUES (?,?,?,?,?)",
                (item_id, g.user["id"], rating, comment or None, utcnow()))
    except sqlite3.IntegrityError:
        flash("You have already submitted feedback for this item.", "error")
    else:
        flash("Thank you for your feedback!", "success")
    return redirect(url_for("claims.view", claim_id=claim["id"]))
