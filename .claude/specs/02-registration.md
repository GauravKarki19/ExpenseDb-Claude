# Spec: Registration

## Overview
Turn the existing `/register` page from a static form into a working sign-up flow. A visitor submits name, email and password; the server validates the input, stores a new user with a werkzeug-hashed password, and the user is shown with a success message and then redirects to the login page. This is Step 2 of the Spendly roadmap and builds on the users table created in the database setup step. It is the prerequisite for login (Step 3) and everything behind it.

## Depends on
- Step 1 — Database setup (`users` table, `get_db()`, `init_db()`)

## Routes
- `GET /register` — render the registration form — public (already exists)
- `POST /register` — validate input, create the user, redirect to `/login` on success, re-render the form with an error message on failure — public

## Database changes
No database changes. The existing `users` table (`id`, `name`, `email` UNIQUE, `password_hash`, `created_at`) is sufficient.

New helpers in `database/db.py` (no inline SQL in routes):
- `get_user_by_email(email)` — return the matching row or `None`
- `create_user(name, email, password)` — hash the password with werkzeug, insert the row, return the new user id; raise `sqlite3.IntegrityError` on a duplicate email

## Templates
- **Create:** none
- **Modify:**
  - `templates/register.html` — change `action="/register"` to `action="{{ url_for('register') }}"`; repopulate `name` and `email` on error (never the password)

## Files to change
- `app.py` — accept `GET` and `POST` on `/register`; add the POST handler
- `database/db.py` — add `get_user_by_email()` and `create_user()`
- `templates/register.html` — `url_for` action and field repopulation

## Files to create
- `tests/test_registration.py` — pytest coverage for the registration flow

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (`generate_password_hash`)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- DB logic lives in `database/db.py`, never inline in the route
- Use `url_for()` for every internal link and redirect
- Validate server-side: name and email non-empty after stripping, email contains a basic valid shape, password at least 8 characters (matches the form placeholder)
- Normalise the email (strip and lowercase) before lookup and insert
- Duplicate email shows a friendly error, not a 500; catch `sqlite3.IntegrityError`
- Use `abort()` for HTTP errors, not raw string returns
- Do not implement login, logout, sessions or any other stub route in this step

## Definition of done
- [ ] `GET /register` renders the form with no errors
- [ ] Submitting a valid name, email and password creates a row in `users` and redirects to `/login`
- [ ] The stored `password_hash` is a werkzeug hash, not the plain password
- [ ] Submitting an email that already exists (for example `demo@spendly.com`) shows an error and creates no new row
- [ ] An email differing only in case or surrounding whitespace is treated as a duplicate
- [ ] A password shorter than 8 characters is rejected with an error message
- [ ] Empty name or email is rejected with an error message
- [ ] On any error, name and email stay filled in and the password field is empty
- [ ] The form action uses `url_for`, not a hardcoded URL
- [ ] `pytest tests/test_registration.py` passes
- [ ] App starts on port 5001 without errors
