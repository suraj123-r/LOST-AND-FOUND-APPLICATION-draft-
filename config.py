"""Application settings.

Secrets (SECRET_KEY, mail passwords) are read from environment variables or
from a local ".env" file, which is NEVER committed to GitHub (see .gitignore).
"""
import os
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _bool(name, default=False):
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY")  # create_app() handles a missing key

    # --- Database (SQLite file inside the "instance" folder) ---
    DATABASE = os.environ.get("DATABASE_PATH") or os.path.join(BASE_DIR, "instance", "lostfound.db")

    # --- Uploads ---
    UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER") or os.path.join(BASE_DIR, "app", "uploads")
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024          # 5 MB per request
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png"}

    # --- Sessions / cookies ---
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", False)   # set True when using HTTPS
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 24 * 14                  # "remember me" = 14 days

    # --- Email (optional). Leave MAIL_SERVER empty to use in-app notifications only ---
    MAIL_SERVER = os.environ.get("MAIL_SERVER", "")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", "587"))
    MAIL_USE_TLS = _bool("MAIL_USE_TLS", True)
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD", "")
    MAIL_FROM = os.environ.get("MAIL_FROM", "")
    APP_BASE_URL = os.environ.get("APP_BASE_URL", "http://127.0.0.1:5000")

    # --- Misc ---
    MIN_FEEDBACK_FOR_AVERAGE = 5     # average rating is shown only after this many reviews
    ITEMS_PER_PAGE = 12
    TIMEZONE_OFFSET_MINUTES = 330    # times are stored in UTC and shown in IST (UTC+5:30)
    PASSWORD_RESET_MINUTES = 30
