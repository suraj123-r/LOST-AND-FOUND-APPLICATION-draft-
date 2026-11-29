"""Registration, login, logout and password reset."""
import hashlib
import secrets

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from ..db import execute, query, utcnow
from ..notify import mail_configured, send_email
from ..security import (login_required, normalize_phone, password_problem, safe_next,
                        valid_email, valid_phone)

bp = Blueprint("auth", __name__)

_DUMMY_HASH = None


def _dummy_hash():
    """Used so a wrong email takes about as long as a wrong password."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = generate_password_hash("not-a-real-password")
    return _DUMMY_HASH


@bp.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("main.dashboard"))
    form, errors = {}, []
    if request.method == "POST":
        form = {k: request.form.get(k, "").strip() for k in ("full_name", "email", "phone")}
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        email = form["email"].lower()
        phone = normalize_phone(form["phone"])

        if not (form["full_name"] and email and phone and password and confirm):
            errors.append("All fields are required.")
        else:
            if len(form["full_name"]) < 2 or len(form["full_name"]) > 80:
                errors.append("Full name must be between 2 and 80 characters.")
            if not valid_email(email):
                errors.append("Please enter a valid email address.")
            if not valid_phone(phone):
                errors.append("Phone number must contain 10 to 13 digits (an optional leading + is allowed).")
            problem = password_problem(password)
            if problem:
                errors.append(problem)
            if password != confirm:
                errors.append("Password and confirm password do not match.")
        if not errors and query("SELECT id FROM users WHERE email = ? OR phone = ?", (email, phone), one=True):
            errors.append("An account with this email or phone number already exists.")

        if not errors:
            now = utcnow()
            execute(
                "INSERT INTO users (full_name, email, phone, password_hash, role, created_at, updated_at) "
                "VALUES (?,?,?,?, 'user', ?, ?)",
                (form["full_name"], email, phone, generate_password_hash(password), now, now))
            flash("Registration successful! Please log in.", "success")
            return redirect(url_for("auth.login"))
        for e in errors:
            flash(e, "error")
        return render_template("register.html", form=form), 400
    return render_template("register.html", form=form)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip()
        password = request.form.get("password", "")
        remember = bool(request.form.get("remember"))
        user = query("SELECT * FROM users WHERE email = ? OR phone = ?",
                     (identifier.lower(), normalize_phone(identifier)), one=True)
        ok = check_password_hash(user["password_hash"] if user else _dummy_hash(), password)
        if user and ok:
            session.clear()                       # new session after login (prevents session fixation)
            session["user_id"] = user["id"]
            session.permanent = remember
            flash(f"Welcome back, {user['full_name'].split(' ')[0]}!", "success")
            return redirect(safe_next(request.form.get("next") or request.args.get("next")) or url_for("main.dashboard"))
        flash("Invalid email/phone number or password.", "error")
        return render_template("login.html", identifier=identifier), 401
    return render_template("login.html", identifier="")


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("main.home"))


def _hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


@bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = query("SELECT * FROM users WHERE email = ?", (email,), one=True) if valid_email(email) else None
        if user:
            token = secrets.token_urlsafe(32)
            execute("INSERT INTO password_resets (user_id, token_hash, expires_at) VALUES (?,?,?)",
                    (user["id"], _hash_token(token),
                     utcnow(current_app.config["PASSWORD_RESET_MINUTES"])))
            link = url_for("auth.reset_password", token=token, _external=True)
            if mail_configured():
                send_email(user["email"], "Reset your Lost & Found password",
                           f"Use this link within {current_app.config['PASSWORD_RESET_MINUTES']} minutes:\n{link}")
            else:
                # DEVELOPMENT MODE: the link is shown only in the server terminal, never on the web page.
                print(f"\n[DEV] Password reset link for {email}:\n{link}\n", flush=True)
        # Same message whether or not the email exists (does not reveal who has an account)
        msg = "If that email is registered, a password reset link has been prepared."
        if not mail_configured():
            msg += " Email delivery is not configured on this server, so in development mode the link is printed in the server terminal."
        flash(msg, "info")
        return redirect(url_for("auth.login"))
    return render_template("forgot_password.html")


@bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    row = query("SELECT * FROM password_resets WHERE token_hash = ? AND used = 0 AND expires_at > ?",
                (_hash_token(token), utcnow()), one=True)
    if row is None:
        flash("This reset link is invalid or has expired. Please request a new one.", "error")
        return redirect(url_for("auth.forgot_password"))
    if request.method == "POST":
        password = request.form.get("password", "")
        problem = password_problem(password)
        if problem or password != request.form.get("confirm_password", ""):
            flash(problem or "Password and confirm password do not match.", "error")
            return render_template("reset_password.html", token=token), 400
        execute("UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
                (generate_password_hash(password), utcnow(), row["user_id"]), commit=False)
        execute("UPDATE password_resets SET used = 1 WHERE user_id = ?", (row["user_id"],), commit=False)
        from ..db import commit
        commit()
        flash("Password updated. You can now log in.", "success")
        return redirect(url_for("auth.login"))
    return render_template("reset_password.html", token=token)
