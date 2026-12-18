# Spec: Profile Page Design

## Overview
Replace the `/profile` stub with a real, designed profile page for the logged-in user. The page shows an account header (avatar initial, name, email, member-since date), summary stat tiles (total spent, number of expenses, top category), a category breakdown, and a table of recent expenses, all in INR (₹). This is Step 4 of the Spendly roadmap; login already redirects here, so it turns the post-login landing into a useful dashboard. The visual design must follow `.claude/skills/frontend-design/SKILL.md` and the existing Spendly look (DM Serif Display / DM Sans, green accent, warm paper background).

## Depends on
- Step 1 — Database setup (`users` and `expenses` tables, `get_db()`, `seed_db()`)
- Step 2 — Registration
- Step 3 — Login and Logout (`session["user_id"]`, `get_user_by_id()`, `current_user` context processor)

## Routes
- `GET /profile` — render the profile page for the current user; redirect to `/login` if not logged in — logged-in

No other new routes. Do not implement the other stub routes (`/expenses/add`, edit, delete).

## Database changes
No schema changes. The existing `users` and `expenses` tables are sufficient.

New read-only helpers in `database/db.py` (all take `user_id`, all parameterised):
- `get_expense_summary(user_id)` — total amount, expense count, and top category (or `None` values when no expenses)
- `get_category_breakdown(user_id)` — list of `(category, total, percentage)` ordered by total descending
- `get_recent_expenses(user_id, limit=10)` — newest first by `date`, then `id`

## Templates
- **Create:**
  - `templates/profile.html` — extends `base.html`; header card, stat tiles, category breakdown, recent expenses table, empty state when the user has no expenses
- **Modify:**
  - `templates/base.html` — only if needed to link the navbar user name to `url_for('profile')` and to allow a page-specific stylesheet via the existing `{% block head %}`

## Files to change
- `app.py` — implement `/profile` (login guard, call db helpers, render template); remove the raw string return
- `database/db.py` — add the three helpers above
- `templates/base.html` — navbar name links to profile (if not already)

## Files to create
- `templates/profile.html`
- `static/css/profile.css` — profile-only styles, loaded via `{% block head %}` (no inline `<style>`)
- `tests/test_profile.py` — pytest coverage for the route and db helpers

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (never expose or render `password_hash`)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- DB logic lives in `database/db.py`, never inline in the route
- Route function stays single-responsibility: guard, fetch, render
- Use `url_for()` for every internal link and redirect — never hardcode URLs
- Unauthenticated access redirects to `url_for('login')`; use `abort()` for HTTP errors, not raw strings
- Currency is INR: render amounts with `₹` and two decimals, never `$`
- Vanilla JS only, and only if genuinely needed; no new packages or CDN libraries
- Page must be responsive (stat tiles and table collapse cleanly on narrow screens)
- Follow `.claude/skills/frontend-design/SKILL.md` for visual quality
- Keep the app on port 5001

## Definition of done
- [ ] Visiting `/profile` while logged out redirects to `/login`
- [ ] Logging in as `demo@spendly.com` / `demo123` lands on a styled profile page, not a plain string
- [ ] The header shows the user's name, email, an avatar initial and the member-since date
- [ ] Stat tiles show correct total spent, expense count and top category for the seeded data
- [ ] The category breakdown lists categories by total descending, with percentages that sum to about 100%
- [ ] The recent expenses table lists up to 10 expenses, newest first, with date, description, category and amount
- [ ] All amounts display with `₹`; no `$` appears anywhere on the page
- [ ] A newly registered user with no expenses sees a friendly empty state and no errors
- [ ] A user only ever sees their own expenses
- [ ] `password_hash` is never present in the rendered HTML
- [ ] No hardcoded hex values in `profile.css`; all colours come from CSS variables
- [ ] The layout is usable at mobile width (about 375px) and desktop width
- [ ] `pytest tests/test_profile.py` passes
- [ ] App starts on port 5001 without errors
