"""Command-line helpers:  flask --app run init-db | create-admin | seed-demo"""
import click
from werkzeug.security import generate_password_hash

from .db import execute, init_db, query, utcnow
from .security import normalize_phone, password_problem, valid_email, valid_phone


def init_app(app):
    @app.cli.command("init-db")
    def init_db_command():
        """Create the database tables (safe to run again)."""
        init_db()
        click.echo("Database initialised.")

    @app.cli.command("create-admin")
    @click.option("--name", prompt="Full name")
    @click.option("--email", prompt="Email")
    @click.option("--phone", prompt="Phone number")
    @click.password_option()
    def create_admin(name, email, phone, password):
        """Create an administrator account (admins cannot register from the website)."""
        init_db()
        email, phone = email.strip().lower(), normalize_phone(phone)
        if not valid_email(email) or not valid_phone(phone):
            raise click.ClickException("Invalid email or phone number.")
        problem = password_problem(password)
        if problem:
            raise click.ClickException(problem)
        if query("SELECT id FROM users WHERE email = ? OR phone = ?", (email, phone), one=True):
            raise click.ClickException("A user with that email or phone already exists.")
        now = utcnow()
        execute("INSERT INTO users (full_name,email,phone,password_hash,role,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
                (name.strip(), email, phone, generate_password_hash(password), "admin", now, now))
        click.echo(f"Administrator {email} created.")

    @app.cli.command("seed-demo")
    def seed_demo():
        """Add demo users and items for a demonstration. DEVELOPMENT ONLY - never use on a real site."""
        init_db()
        if query("SELECT id FROM users WHERE email = 'admin@demo.local'", one=True):
            click.echo("Demo data already present.")
            return
        now = utcnow()
        users = [
            ("Demo Admin", "admin@demo.local", "9000000001", "admin"),
            ("Asha Rao", "asha@demo.local", "9000000002", "user"),
            ("Ravi Kumar", "ravi@demo.local", "9000000003", "user"),
        ]
        ids = {}
        for name, email, phone, role in users:
            ids[email] = execute(
                "INSERT INTO users (full_name,email,phone,password_hash,role,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
                (name, email, phone, generate_password_hash("Demo@12345"), role, now, now))
        items = [
            ("asha@demo.local", "lost", "Identity Cards", "College ID card", "Blue lanyard with a CSE department ID card.", "Library, 2nd floor", "2026-11-10", "Name written on the back in pen"),
            ("ravi@demo.local", "found", "Wallets", "Black leather wallet", "Black wallet found near the canteen.", "Canteen", "2026-11-12", "Contains a photo of a temple tucked behind the cards"),
            ("ravi@demo.local", "found", "Keys", "Bunch of keys", "Three keys with a red keychain.", "Parking area", "2026-11-14", "Keychain has the letter 'A' engraved"),
            ("asha@demo.local", "lost", "Electronics", "Silver earbuds case", "White earbuds case with a small scratch.", "Lab 3", "2026-11-15", None),
        ]
        for email, rtype, cat, title, desc, loc, d, hidden in items:
            item_id = execute(
                "INSERT INTO items (user_id,report_type,category,title,description,location,item_date,hidden_details,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (ids[email], rtype, cat, title, desc, loc, d, hidden, now, now))
            execute("INSERT INTO status_history (item_id,old_status,new_status,changed_by,note,created_at) VALUES (?,?,?,?,?,?)",
                    (item_id, None, "Submitted", ids[email], "Report submitted", now))
        click.echo("Demo data added. Password for all demo users: Demo@12345 (admin: admin@demo.local)")
