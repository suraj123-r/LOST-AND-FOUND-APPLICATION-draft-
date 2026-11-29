"""Application factory: creates and configures the Flask app."""
import os
import secrets
import sqlite3
from datetime import date, datetime, timedelta

from flask import Flask, g, render_template, request

from config import Config
from . import db, security
from .constants import CATEGORIES, ITEM_STATUSES


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    if not app.config.get("SECRET_KEY"):
        if app.config.get("TESTING") or os.environ.get("FLASK_DEBUG") == "1":
            app.config["SECRET_KEY"] = "dev-secret-not-for-production"
        else:
            # No key configured: use a random one (sessions reset on restart). Set SECRET_KEY in .env!
            app.config["SECRET_KEY"] = secrets.token_hex(32)
            app.logger.warning("SECRET_KEY is not set. Using a temporary random key.")

    os.makedirs(os.path.dirname(app.config["DATABASE"]), exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    db.init_app(app)
    security.init_app(app)

    from .routes import admin, auth, claims, items, main
    for module in (main, auth, items, claims, admin):
        app.register_blueprint(module.bp)

    from . import cli
    cli.init_app(app)

    register_template_helpers(app)
    register_error_handlers(app)
    return app


def register_template_helpers(app):
    @app.template_filter("localtime")
    def localtime(value, fmt="%d %b %Y, %I:%M %p"):
        if not value:
            return ""
        t = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
        t += timedelta(minutes=app.config["TIMEZONE_OFFSET_MINUTES"])
        return t.strftime(fmt)

    @app.template_filter("datefmt")
    def datefmt(value):
        try:
            return datetime.strptime(value, "%Y-%m-%d").strftime("%d %b %Y")
        except (TypeError, ValueError):
            return value or ""

    @app.template_filter("first_name")
    def first_name(full_name):
        return (full_name or "").split(" ")[0]

    @app.template_filter("status_class")
    def status_class(status):
        return (status or "").lower().replace(" ", "-")

    @app.context_processor
    def inject_globals():
        unread = 0
        if g.get("user"):
            unread = db.query(
                "SELECT COUNT(*) AS n FROM notifications WHERE user_id = ? AND is_read = 0",
                (g.user["id"],), one=True)["n"]
        return {"unread_count": unread, "CATEGORIES": CATEGORIES, "ITEM_STATUSES": ITEM_STATUSES,
                "now_date": date.today().isoformat()}


def register_error_handlers(app):
    def show(code, title, message):
        return render_template("error.html", code=code, title=title, message=message), code

    @app.errorhandler(400)
    def bad_request(e):
        return show(400, "Invalid request", getattr(e, "description", None) or "The request could not be processed.")

    @app.errorhandler(403)
    def forbidden(e):
        return show(403, "Access denied", "You do not have permission to open this page.")

    @app.errorhandler(404)
    def not_found(e):
        return show(404, "Page not found", "The page or record you are looking for does not exist.")

    @app.errorhandler(413)
    def too_large(e):
        return show(413, "File too large", "The upload is larger than the 5 MB limit. Please choose a smaller image.")

    @app.errorhandler(sqlite3.Error)
    def database_error(e):
        app.logger.exception("Database error")
        return show(500, "Database problem", "Something went wrong while accessing the database. Please try again later.")

    @app.errorhandler(500)
    def server_error(e):
        # The real traceback goes to the server log only, never to the visitor.
        return show(500, "Something went wrong", "An unexpected error occurred. Please try again later.")
