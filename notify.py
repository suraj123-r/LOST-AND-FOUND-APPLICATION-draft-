"""Notifications.

* In-app notifications are ALWAYS saved (table "notifications").
* Email is attempted only when MAIL_SERVER is configured. The result is stored honestly
  as 'sent', 'failed' or 'not_configured' - the app never claims an email was delivered
  unless the mail server accepted it.
* SMS is NOT implemented (it needs a paid provider). See README for how it could be added.
"""
import smtplib
from email.message import EmailMessage

from flask import current_app

from .db import execute, query, utcnow


def mail_configured():
    cfg = current_app.config
    return bool(cfg.get("MAIL_SERVER") and cfg.get("MAIL_FROM"))


def send_email(to_address, subject, body):
    """Return 'sent', 'failed' or 'not_configured'."""
    if not mail_configured():
        return "not_configured"
    cfg = current_app.config
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = cfg["MAIL_FROM"], to_address, subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(cfg["MAIL_SERVER"], cfg["MAIL_PORT"], timeout=10) as smtp:
            if cfg["MAIL_USE_TLS"]:
                smtp.starttls()
            if cfg["MAIL_USERNAME"]:
                smtp.login(cfg["MAIL_USERNAME"], cfg["MAIL_PASSWORD"])
            smtp.send_message(msg)
        return "sent"
    except (OSError, smtplib.SMTPException) as exc:
        current_app.logger.warning("Email to user failed: %s", exc)
        return "failed"


def notify(user_id, message, link=None):
    """Save an in-app notification and try to email it (never includes private details)."""
    user = query("SELECT email FROM users WHERE id = ?", (user_id,), one=True)
    email_status = "not_configured"
    if user is not None:
        body = message
        if link:
            body += "\n\nOpen: " + current_app.config["APP_BASE_URL"].rstrip("/") + link
        email_status = send_email(user["email"], "Lost & Found update", body)
    execute(
        "INSERT INTO notifications (user_id, message, link, email_status, created_at) VALUES (?,?,?,?,?)",
        (user_id, message, link, email_status, utcnow()),
        commit=False,
    )


def notify_admins(message, link=None):
    for admin in query("SELECT id FROM users WHERE role = 'admin'"):
        notify(admin["id"], message, link)
