"""Security helpers: login/admin decorators, CSRF protection, validation, image upload checks."""
import hmac
import os
import re
import secrets
import uuid
from functools import wraps

from flask import abort, current_app, flash, g, redirect, request, session, url_for
from PIL import Image

from .db import query

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^\+?\d{10,13}$")


# ----------------------------------------------------------------- validation
def normalize_phone(raw):
    return re.sub(r"[\s\-()]", "", (raw or "").strip())


def valid_email(email):
    return bool(EMAIL_RE.match(email or "")) and len(email) <= 254


def valid_phone(phone):
    return bool(PHONE_RE.match(phone or ""))


def password_problem(password):
    """Return a message if the password is weak, otherwise None."""
    if len(password) < 8:
        return "Password must be at least 8 characters long."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Password must contain at least one letter and one number."
    return None


def safe_next(target):
    """Only allow redirects to paths inside this site (prevents open-redirect attacks)."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return None


# ----------------------------------------------------------------- CSRF
def csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)
    return session["csrf_token"]


def init_app(app):
    @app.before_request
    def load_user():
        g.user = None
        uid = session.get("user_id")
        if uid is not None:
            g.user = query("SELECT * FROM users WHERE id = ?", (uid,), one=True)
            if g.user is None:
                session.clear()

    @app.before_request
    def csrf_protect():
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            expected = session.get("csrf_token")
            sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
            if not expected or not sent or not hmac.compare_digest(expected, sent):
                abort(400, "Your form session expired or was invalid. Please go back, refresh the page and try again.")

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
            "form-action 'self'; frame-ancestors 'none'",
        )
        return resp

    app.jinja_env.globals["csrf_token"] = csrf_token


# ----------------------------------------------------------------- access control
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Please log in to continue.", "info")
            nxt = request.full_path.rstrip("?") if request.method == "GET" else None
            return redirect(url_for("auth.login", next=nxt))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    """Checked on the SERVER for every admin route (hiding buttons is not security)."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Please log in to continue.", "info")
            return redirect(url_for("auth.login"))
        if g.user["role"] != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


# ----------------------------------------------------------------- image upload
def save_image(file_storage):
    """Validate and store an uploaded photo.

    Returns (filename, error_message). If no file was chosen: (None, None).
    Checks: file extension, real image content (via Pillow), JPEG/PNG only.
    The image is re-encoded under a random name so hidden payloads are discarded.
    """
    if not file_storage or not file_storage.filename:
        return None, None

    name = file_storage.filename
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in current_app.config["ALLOWED_IMAGE_EXTENSIONS"]:
        return None, "Only JPG, JPEG or PNG images are allowed."

    try:
        img = Image.open(file_storage.stream)
        fmt = img.format
        img.verify()                      # checks the file really is an image
        if fmt not in ("JPEG", "PNG"):
            return None, "The file is not a valid JPG or PNG image."
        file_storage.stream.seek(0)
        img = Image.open(file_storage.stream)
        img.load()
        if fmt == "JPEG":
            img = img.convert("RGB")
            new_ext = "jpg"
        else:
            new_ext = "png"
        img.thumbnail((1600, 1600))
        folder = current_app.config["UPLOAD_FOLDER"]
        os.makedirs(folder, exist_ok=True)
        filename = f"{uuid.uuid4().hex}.{new_ext}"
        img.save(os.path.join(folder, filename), format=fmt)
        return filename, None
    except Exception:  # Pillow raises many different errors for damaged files
        return None, "The file could not be read as an image. Please upload a valid JPG or PNG."


def delete_image(filename):
    if not filename:
        return
    path = os.path.join(current_app.config["UPLOAD_FOLDER"], os.path.basename(filename))
    try:
        os.remove(path)
    except OSError:
        pass
