# Spec: Profile Backend Connection

## Overview
Step 5 makes the `/profile` route serve only live SQLite data and removes the temporary preview-data hook left from the Step 4 UI work. The route is split into three thin adapter sections in `app.py` (transaction history, summary stats, category breakdown) that call the existing helpers in `database/db.py`. Three parallel subagents each own one section.

## Depends on
- Step 1: Database setup (`get_db()`, `init_db()`, `seed_db()`)
- Step 2: Registration
- Step 3: Login / Logout (`session["user_id"]`)
- Step 4: Profile page UI (`templates/profile.html`, `static/css/profile.css`)

## Routes
No new routes. `GET /profile` is modified: logged-in only, redirects to `/login` otherwise.

## Database changes
None. All SQL stays in `database/db.py` (no `database/queries.py`). Existing helpers:
- `get_expense_summary(user_id)` -> `{total, count, top_category}`
- `get_category_breakdown(user_id)` -> `[{category, total, percent}]`, total descending, percents sum to 100
- `get_recent_expenses(user_id, limit=10)` -> rows with `id, amount, category, date, description`, newest first

## Templates
No changes; `templates/profile.html` already consumes these shapes.

## Files to change
- `app.py` — remove `PREVIEW_DATA` / `SPENDLY_PROFILE_PREVIEW`; add `_profile_transactions`, `_profile_summary`, `_profile_breakdown` in marked sections; `inr` filter treats `None` as 0
- `CLAUDE.md` — route table and db.py note brought up to date

## Files to create
- `tests/test_profile_transactions.py`, `tests/test_profile_summary.py`, `tests/test_profile_breakdown.py`

## New dependencies
None.

## Rules for implementation
- No ORMs; parameterised queries only; no SQL in route functions or `app.py`
- Use CSS variables; all templates extend `base.html`
- Currency is INR (₹), never `$`
- Empty users: total 0, count 0, top category None, empty breakdown and list, no errors

## Definition of done
- [ ] `grep -n PREVIEW app.py` returns nothing
- [ ] Demo user (`demo@spendly.com` / `demo123`) sees 8 expenses totalling ₹5,045.25, top category Shopping, 7 categories summing to 100%
- [ ] Expenses are listed newest first, at most 10 rows
- [ ] A new user sees ₹0.00, 0 expenses and the empty state
- [ ] Logged-out `/profile` redirects to `/login`
- [ ] All amounts show ₹; no `$` on the page
- [ ] `pytest` passes
