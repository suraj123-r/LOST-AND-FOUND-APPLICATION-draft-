"""Report an item, browse/search, item details, edit/close/delete own reports, image serving."""
from datetime import date, datetime

from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template,
                   request, send_from_directory, url_for)

from ..constants import (CATEGORIES, EDITABLE_ITEM_STATUSES, ITEM_STATUSES, REPORT_TYPES,
                         UNCLAIMABLE_ITEM_STATUSES, CLAIM_PENDING_FINDER)
from ..db import commit, execute, query, utcnow
from ..notify import notify
from ..security import delete_image, login_required, save_image
from ..services import active_claim_count, can_view_item, set_item_status

bp = Blueprint("items", __name__)


def _like(text):
    """Escape % and _ so users cannot craft wildcard searches."""
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _validate_report_form(form):
    errors = []
    data = {k: form.get(k, "").strip() for k in
            ("report_type", "category", "title", "description", "location", "item_date", "hidden_details")}
    if data["report_type"] not in REPORT_TYPES:
        errors.append("Please choose whether the item is Lost or Found.")
    if data["category"] not in CATEGORIES:
        errors.append("Please choose a valid category.")
    if not 3 <= len(data["title"]) <= 100:
        errors.append("Title must be between 3 and 100 characters.")
    if not 10 <= len(data["description"]) <= 1000:
        errors.append("Description must be between 10 and 1000 characters.")
    if not 2 <= len(data["location"]) <= 150:
        errors.append("Location must be between 2 and 150 characters.")
    try:
        d = datetime.strptime(data["item_date"], "%Y-%m-%d").date()
        if d > date.today():
            errors.append("The date cannot be in the future.")
    except ValueError:
        errors.append("Please enter a valid date.")
    if len(data["hidden_details"]) > 500:
        errors.append("Private verification details must be 500 characters or fewer.")
    return data, errors


def _get_item_or_404(item_id):
    item = query("SELECT i.*, u.full_name AS reporter_name FROM items i JOIN users u ON u.id = i.user_id "
                 "WHERE i.id = ?", (item_id,), one=True)
    if item is None:
        abort(404)
    return item


@bp.route("/report", methods=["GET", "POST"])
@login_required
def report():
    form, errors = {"report_type": request.args.get("type", "lost")}, []
    if request.method == "POST":
        form, errors = _validate_report_form(request.form)
        filename, img_error = save_image(request.files.get("image"))
        if img_error:
            errors.append(img_error)
        if not errors:
            now = utcnow()
            try:
                item_id = execute(
                    "INSERT INTO items (user_id, report_type, category, title, description, location, item_date, "
                    "image_filename, hidden_details, status, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (g.user["id"], form["report_type"], form["category"], form["title"], form["description"],
                     form["location"], form["item_date"], filename, form["hidden_details"] or None,
                     "Submitted", now, now), commit=False)
                execute("INSERT INTO status_history (item_id, old_status, new_status, changed_by, note, created_at) "
                        "VALUES (?,?,?,?,?,?)", (item_id, None, "Submitted", g.user["id"], "Report submitted", now),
                        commit=False)
                notify(g.user["id"], f"Your {form['report_type']} report \"{form['title']}\" was submitted.",
                       url_for("items.detail", item_id=item_id))
                commit()
            except Exception:
                delete_image(filename)     # do not leave an orphan file behind
                raise
            flash("Your report was submitted successfully.", "success")
            return redirect(url_for("items.detail", item_id=item_id))
        for e in errors:
            flash(e, "error")
        return render_template("report_form.html", form=form, editing=False), 400
    return render_template("report_form.html", form=form, editing=False)


@bp.route("/items")
@login_required
def browse():
    args = request.args
    q = args.get("q", "").strip()[:100]
    rtype = args.get("type", "")
    category = args.get("category", "")
    location = args.get("location", "").strip()[:100]
    status = args.get("status", "")

    where, params = ["i.is_hidden = 0"], []
    if q:
        where.append("(i.title LIKE ? ESCAPE '\\' OR i.description LIKE ? ESCAPE '\\')")
        params += [_like(q), _like(q)]
    if rtype in REPORT_TYPES:
        where.append("i.report_type = ?"); params.append(rtype)
    if category in CATEGORIES:
        where.append("i.category = ?"); params.append(category)
    if location:
        where.append("i.location LIKE ? ESCAPE '\\'"); params.append(_like(location))
    if status in ITEM_STATUSES:
        where.append("i.status = ?"); params.append(status)
    where_sql = " AND ".join(where)

    per_page = current_app.config["ITEMS_PER_PAGE"]
    total = query(f"SELECT COUNT(*) n FROM items i WHERE {where_sql}", params, one=True)["n"]
    pages = max(1, -(-total // per_page))
    try:
        page = min(max(1, int(args.get("page", 1))), pages)
    except ValueError:
        page = 1
    rows = query(
        f"SELECT i.*, u.full_name AS reporter_name FROM items i JOIN users u ON u.id = i.user_id "
        f"WHERE {where_sql} ORDER BY i.created_at DESC, i.id DESC LIMIT ? OFFSET ?",
        params + [per_page, (page - 1) * per_page])
    filters = {"q": q, "type": rtype, "category": category, "location": location, "status": status}
    return render_template("browse.html", items=rows, filters=filters, total=total, page=page, pages=pages,
                           filter_args={k: v for k, v in filters.items() if v})


@bp.route("/items/<int:item_id>")
@login_required
def detail(item_id):
    item = _get_item_or_404(item_id)
    if not can_view_item(item, g.user):
        abort(404)
    is_owner = item["user_id"] == g.user["id"]
    my_claim = query("SELECT * FROM claims WHERE item_id = ? AND claimant_id = ? ORDER BY id DESC",
                     (item_id, g.user["id"]), one=True)
    can_claim = (not is_owner and not item["is_hidden"] and item["status"] not in UNCLAIMABLE_ITEM_STATUSES
                 and not (my_claim and my_claim["status"] in ("Pending Finder Review", "Under Admin Review", "Approved")))
    pending_for_owner = 0
    if is_owner:
        pending_for_owner = query("SELECT COUNT(*) n FROM claims WHERE item_id = ? AND status = ?",
                                  (item_id, CLAIM_PENDING_FINDER), one=True)["n"]
    return render_template("item_detail.html", item=item, is_owner=is_owner, my_claim=my_claim,
                           can_claim=can_claim, pending_for_owner=pending_for_owner,
                           can_edit=is_owner and item["status"] in EDITABLE_ITEM_STATUSES)


@bp.route("/items/<int:item_id>/edit", methods=["GET", "POST"])
@login_required
def edit(item_id):
    item = _get_item_or_404(item_id)
    if item["user_id"] != g.user["id"]:
        abort(403)
    if item["status"] not in EDITABLE_ITEM_STATUSES:
        flash("This report can no longer be edited because it is already being verified or is finished.", "error")
        return redirect(url_for("items.detail", item_id=item_id))
    if request.method == "POST":
        form, errors = _validate_report_form(request.form)
        filename, img_error = save_image(request.files.get("image"))
        if img_error:
            errors.append(img_error)
        if not errors:
            execute("UPDATE items SET report_type=?, category=?, title=?, description=?, location=?, item_date=?, "
                    "hidden_details=?, image_filename=COALESCE(?, image_filename), updated_at=? WHERE id=?",
                    (form["report_type"], form["category"], form["title"], form["description"], form["location"],
                     form["item_date"], form["hidden_details"] or None, filename, utcnow(), item_id))
            if filename:
                delete_image(item["image_filename"])
            flash("Report updated.", "success")
            return redirect(url_for("items.detail", item_id=item_id))
        delete_image(filename)
        for e in errors:
            flash(e, "error")
        return render_template("report_form.html", form=form, editing=True, item=item), 400
    return render_template("report_form.html", form=dict(item), editing=True, item=item)


@bp.route("/items/<int:item_id>/close", methods=["POST"])
@login_required
def close(item_id):
    item = _get_item_or_404(item_id)
    if item["user_id"] != g.user["id"]:
        abort(403)
    if item["status"] in ("Approved", "Item Returned", "Closed"):
        flash("This report cannot be closed in its current state.", "error")
    elif active_claim_count(item_id):
        flash("Please wait for the open claim on this item to be resolved before closing it.", "error")
    else:
        set_item_status(item_id, "Closed", g.user["id"], "Closed by the person who reported it")
        commit()
        flash("Report closed.", "success")
    return redirect(url_for("items.detail", item_id=item_id))


@bp.route("/items/<int:item_id>/delete", methods=["POST"])
@login_required
def delete(item_id):
    item = _get_item_or_404(item_id)
    if item["user_id"] != g.user["id"]:
        abort(403)
    has_claims = query("SELECT COUNT(*) n FROM claims WHERE item_id = ?", (item_id,), one=True)["n"]
    if item["status"] != "Submitted" or has_claims:
        flash("Only reports that have no claims and are still 'Submitted' can be deleted. You can close it instead.", "error")
        return redirect(url_for("items.detail", item_id=item_id))
    execute("DELETE FROM items WHERE id = ?", (item_id,))
    delete_image(item["image_filename"])
    flash("Report deleted.", "success")
    return redirect(url_for("main.status"))


@bp.route("/uploads/<path:filename>")
@login_required
def uploaded_file(filename):
    # send_from_directory refuses paths that try to leave the upload folder (e.g. ../../secret)
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], filename)
