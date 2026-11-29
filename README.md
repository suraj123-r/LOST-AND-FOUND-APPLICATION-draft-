# Lost and Found Application

**Team Future Coders** | Channabasaveshwara Institute of Technology, Gubbi | Dept. of CSE
Community / Societal Project (1BCP308), Semester III. Mentor: Asst. Prof. Lalitha Bandeppa

| Member | USN | Role |
|--------|-----|------|
| Suraj R | 1CG25CS145 | Team Leader, Frontend |
| Vikas TR | 1CG25CS163 | Backend and Database |
| Shubham | 1CG25CS137 | UI/UX Design and Testing |
| Tharun C L | 1CG25CS153 | Documentation and Git/GitHub |

A web application where the college community reports lost and found items, searches existing reports, and recovers belongings through a **three-party ownership verification** (claimant, finder, administrator).

Built with **Python + Flask**, **SQLite**, HTML5, CSS3 and a little JavaScript.

---

## 1. What changed from the original prototype

Your original prototype was a Node.js/Express app that stored data in a JSON file. It is kept untouched in `legacy_prototype/` for reference (nothing was deleted). The new app follows the project brief (Flask + SQLite).

| Reused from the prototype | New |
|---------------------------|-----|
| Colours (navy `#2c3e50`, green `#08503f`), Segoe UI font, white rounded cards | Flask backend, SQLite database, login and registration |
| Lost/Found badges (red/green), form layout, filter bar idea | Dashboard, item details page, claims, admin dashboard, feedback |
| Fields: type, category, title, description, location, date | Image upload, private verification details, status history |

The prototype's single sample record (it contained a real phone number and email) was **not** imported. You may delete `legacy_prototype/` from the GitHub copy if you prefer a clean repository.

Design decisions to mention in your viva:
* **Browsing requires login.** Item photos can show ID cards, so reports are visible only to registered users.
* **Login uses email or phone number** (the registration form has no username).

## 2. Dependencies and why

| Package | Why it is needed |
|---------|------------------|
| Flask | Web framework: routes, templates, sessions |
| Werkzeug | Password hashing and safe file serving (installed with Flask) |
| Pillow | Checks that an upload is really a JPG/PNG and re-saves it safely |
| python-dotenv | Reads secrets from the `.env` file |

**Note:** the brief suggested Flask-SQLAlchemy, Flask-Login and CSRF extensions. This version deliberately uses Python's built-in `sqlite3` module plus small, readable helper code (`app/db.py`, `app/security.py`) instead. Fewer libraries means fewer things to install and a code base your team can explain line by line. What those extensions would provide (hashing, sessions, login protection, CSRF tokens) is implemented and tested.

## 3. Setup (Windows, VS Code)

Requires Python 3.10 or newer.

```bash
# 1. open the project folder in VS Code, then open the terminal
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

# 2. create your settings file
copy .env.example .env            # macOS/Linux: cp .env.example .env
#    then edit .env and set SECRET_KEY to a long random value:
python -c "import secrets; print(secrets.token_hex(32))"

# 3. create the database
flask --app run init-db

# 4. create the administrator account (admins cannot register on the website)
flask --app run create-admin

# 5. (optional) add demo users and items for a demonstration
flask --app run seed-demo         # demo password: Demo@12345, admin: admin@demo.local

# 6. run
python run.py
```
Open http://127.0.0.1:5000

**Never use `seed-demo` on a real, public site** (its passwords are public).

## 4. Project structure

```
lost_and_found/
├── app/
│   ├── __init__.py        creates the app, error pages, template helpers
│   ├── db.py              database connection and query helpers
│   ├── schema.sql         all tables
│   ├── security.py        login/admin checks, CSRF, validation, image checks
│   ├── services.py        shared logic: status history, admin log, ratings
│   ├── notify.py          in-app notifications + optional email
│   ├── cli.py             init-db, create-admin, seed-demo commands
│   ├── routes/            main.py auth.py items.py claims.py admin.py
│   ├── templates/         HTML pages (Jinja2); templates/admin/ for admin pages
│   ├── static/            css/, js/, images/ (logo)
│   └── uploads/           uploaded photos (not committed to GitHub)
├── instance/              the SQLite database file (not committed)
├── tests/                 automated tests + report generator
├── docs/                  DATABASE.md, TEST_REPORT.md
├── legacy_prototype/      your original Node.js prototype
├── config.py  run.py  requirements.txt  .env.example  .gitignore
```

How a request flows: browser -> route in `app/routes/*.py` -> checks in `security.py` -> SQL through `db.py` -> a template in `templates/` -> HTML back to the browser.

## 5. Feature status

| Feature | Status |
|---------|--------|
| Home page, branding, responsive layout | Implemented |
| Registration (validation, duplicate check, hashed passwords) | Implemented, tested |
| Login (email or phone), logout, remember me, protected pages | Implemented, tested |
| Forgot password | Implemented, tested. Without email setup, the reset link is printed in the **server terminal** only (development mode) |
| User dashboard (profile, summary, recent items, notifications) | Implemented |
| Report lost/found item with image upload; edit, close, delete own report | Implemented, tested |
| Browse, search (title, description), filters (category, type, location, status), pagination | Implemented, tested (real SQL queries) |
| Item details (no private data shown) | Implemented, tested |
| Three-party ownership verification | Implemented, tested |
| Application status page with status history | Implemented, tested |
| Admin dashboard (users, reports, claims, recovered, feedback, activity log, hide/restore reports, status updates) | Implemented, tested |
| Feedback and ratings (average shown only after 5 reviews) | Implemented, tested |
| In-app notifications | Implemented, tested |
| Email notifications | Implemented but **needs your SMTP settings in `.env`**. Tested only with a simulated mail server. The app records `sent` / `failed` / `not configured` honestly |
| SMS notifications | **Not implemented** (needs a paid provider such as Twilio or MSG91, and credentials in `.env`) |
| Extras such as login rate limiting, CAPTCHA, user deactivation | Not implemented |

### Verification workflow
1. Claimant opens an item and submits private identifying details ("This is mine" on a found item, "I found this" on a lost item). The item becomes *Verification Pending*.
2. The reporter (finder) sees the details, compares them with the private details saved on the report, and answers *consistent* or *do not match*.
3. An administrator reviews both sides and **approves or rejects** (a reason is required to reject). Nothing is approved automatically. If the finder never responds, the admin must tick an override box, which is recorded.
4. After handover the admin marks the item *returned*. Both people can then leave feedback.

This is an application-level check, not legal proof of ownership.

## 6. Security decisions (simple language)
* **Passwords** are stored only as salted hashes (Werkzeug scrypt). Plain passwords are never saved.
* **Sessions** are signed cookies (HttpOnly, SameSite=Lax); the session is renewed at login. Set `SESSION_COOKIE_SECURE=True` when using HTTPS.
* **CSRF**: every form carries a secret token; POST requests without it are rejected.
* **SQL injection**: all queries use `?` placeholders; search wildcards are escaped.
* **XSS**: Jinja2 escapes all output; the Content-Security-Policy header blocks inline scripts.
* **Uploads**: extension check, real-image check with Pillow, 5 MB limit, random file names, image re-encoded, stored outside `static/`, served only to logged-in users.
* **Access control** is checked on the server for every sensitive route (own reports, claims, admin pages), not only by hiding buttons.
* **Privacy**: other users never see your email or phone. Admins see contact details only on the admin Users/Reports pages.
* **Secrets** live in `.env`, which `.gitignore` excludes. Debug mode is off unless `FLASK_DEBUG=1`; users see friendly error pages, never tracebacks.

## 7. Testing
```bash
python -m unittest discover -s tests -v     # run all tests
python tests/run_report.py                  # run and regenerate docs/TEST_REPORT.md
```
`docs/TEST_REPORT.md` is generated from real test runs. Things you must still check by hand: pages on real phones, real email delivery, and deployment.

## 8. Upload to GitHub
```bash
git init
git add .
git status                       # check that .env and instance/*.db are NOT listed
git commit -m "Lost and Found application"
git branch -M main
# create an empty repository on github.com, then:
git remote add origin https://github.com/<your-username>/lost-and-found.git
git push -u origin main
```
Never commit `.env`, the database, uploaded photos or passwords.

## 9. Deployment options (after the demo)
* **PythonAnywhere** (free tier available): easy for Flask + SQLite. Upload the code, set the environment variables, and point the web app at `run.py` (`app`).
* **Render / Railway**: connect the GitHub repo, start command `gunicorn run:app` (add `gunicorn` to requirements), set variables in the dashboard. Free tiers may erase the SQLite file and photos on restart, so use a persistent disk or MySQL/PostgreSQL.
* **College server**: run behind Nginx with HTTPS.

In production: set a strong `SECRET_KEY`, `FLASK_DEBUG=0`, `SESSION_COOKIE_SECURE=True`, use HTTPS, and configure email.

## 10. Environment variables (`.env`)
See `.env.example`. `SECRET_KEY` is the only required one. `MAIL_*` enables email. No credentials are hard-coded anywhere.
