# Spec: Login and Logout

## Overview
Make the existing `/login` page functional and replace the `/logout` stub. A visitor submits email and password; the server verifies them against the stored werkzeug hash, stores the user id in the Flask session, adn shows a successful login message and redirects to the profile page. Logout clears the session and returns the user to the landing page. This is Step 3 of the Spendly roadmap; it builds on registration and is the prerequisite for every logged-in page (profile, expenses).

## Depends on
- Step 1 — Database setup (`users` table, `get_db()`)
- Step 2 — Registration (`create_user()`, `get_user_by_email()`, flash messages, `app.secret_key`)

## Routes
- `GET /login` — render the sign-in form; redirect to `/profile` if already logged in — public (already exists)
- `POST /login` — validate credentials, set session, redirect to `/profile` on success, re-render form with an error on failure — public
- `GET /logout` — clear the session, flash a confirmation, redirect to `/` — logged-in (harmless if not logged in)

## Database changes
No database changes. The existing `users` table is sufficient.

New helper in `database/db.py`:
- `get_user_by_id(user_id)` — return the matching row or `None` (used to load the current user)

## Templates
- **Create:** none
- **Modify:**
  - `templates/login.html` — change `action="/login"` to `action="{{ url_for('login') }}"`; repopulate `email` on error (never the password)
  - `templates/base.html` — navbar shows "Sign in" / "Get started" when logged out, and the user's name plus a "Sign out" link (`url_for('logout')`) when logged in

## Files to change
- `app.py` — accept `GET` and `POST` on `/login`; implement `/logout`; set `session["user_id"]`; context processor exposing `current_user` to templates
- `database/db.py` — add `get_user_by_id()`
- `templates/login.html` — `url_for` action and email repopulation
- `templates/base.html` — auth-aware navbar

## Files to create
- `tests/test_login_logout.py` — pytest coverage for login and logout

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug; verify with `check_password_hash`, never compare plain text
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- DB logic lives in `database/db.py`, never inline in routes
- Use `url_for()` for every internal link and redirect
- Normalise the email (strip and lowercase) before lookup
- Use a single generic error ("Invalid email or password.") for both unknown email and wrong password — do not reveal which was wrong
- Empty email or password shows an error, not a 500
- Store only `user_id` in the session; call `session.clear()` on logout (and before setting the id on login)
- Use `abort()` for HTTP errors, not raw string returns
- Do not implement `/profile` or any other stub route in this step; the post-login redirect targets `url_for('profile')` even though it is still a stub
- Keep the app on port 5001

## Definition of done
- [ ] `GET /login` renders the form with no errors
- [ ] Logging in as `demo@spendly.com` / `demo123` redirects to `/profile`
- [ ] A wrong password shows "Invalid email or password." and does not log in
- [ ] An unknown email shows the same "Invalid email or password." message
- [ ] An email with different case or surrounding whitespace still logs in
- [ ] Empty email or password is rejected with an error message
- [ ] On error, the email stays filled in and the password field is empty
- [ ] After login, the navbar shows the user's name and a "Sign out" link instead of "Sign in" / "Get started"
- [ ] Visiting `/login` while logged in redirects to `/profile`
- [ ] `GET /logout` clears the session and redirects to `/` with a confirmation message
- [ ] After logout, the navbar shows "Sign in" / "Get started" again
- [ ] The form action uses `url_for`, not a hardcoded URL
- [ ] `pytest tests/test_login_logout.py` passes
- [ ] App starts on port 5001 without errors
