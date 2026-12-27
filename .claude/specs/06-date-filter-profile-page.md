# Spec: Date Filter for Profile Page

## Overview
Let a logged-in user narrow the `/profile` page to a date range. The summary tiles, category breakdown and recent expenses table currently cover all of a user's expenses; this step makes all three respond to the same filter, chosen from quick presets or a custom "From / To" range. This is Step 6 of the Spendly roadmap. It builds on the live profile data from Step 5 and comes before the add, edit and delete expense steps.

## Depends on
- Step 1: Database setup (`expenses.date` stored as `YYYY-MM-DD` text)
- Step 3: Login and Logout (`session["user_id"]`)
- Step 4: Profile page UI (`templates/profile.html`, `static/css/profile.css`)
- Step 5: Profile backend connection (summary, breakdown and recent expense helpers)

## Routes
No new routes. `GET /profile` (logged-in) gains two optional query parameters:
- `start_date`: `YYYY-MM-DD`, inclusive
- `end_date`: `YYYY-MM-DD`, inclusive

Either may be given alone. With neither, the page behaves as it does today (all time).

## Preset ranges
Calendar months, based on the date returned by `app._today()` (the single source of "today", so tests can patch it):

| Preset | `start_date` | `end_date` |
|---|---|---|
| All time | none | none |
| This month | 1st of this month | last day of this month |
| Last month | 1st of last month | last day of last month |
| Last 3 months | 1st of the month two months back | last day of this month |

## Database changes
No database changes. No new tables, columns or constraints.

Extend the existing helpers in `database/db.py` with optional `start_date=None` and `end_date=None` arguments:
- `get_expense_summary(user_id, start_date=None, end_date=None)`: total, count and top category within the range
- `get_category_breakdown(user_id, start_date=None, end_date=None)`: percentages are relative to the filtered total, use largest-remainder rounding, are never negative and still sum to 100
- `get_recent_expenses(user_id, limit=10, start_date=None, end_date=None)`: newest 10 within the range

## Templates
- **Create:** none
- **Modify:** `templates/profile.html`
  - Filter bar between the account header and the stat tiles
  - Preset links: All time, This month, Last month, Last 3 months (the active one is visibly marked)
  - A `GET` form with two `<input type="date">` fields, an Apply button and a Clear link, with the current values kept filled in
  - Error message for invalid input
  - Separate empty state for "no expenses in this range", distinct from the existing "No expenses yet"

## Files to change
- `app.py`: read and validate the query parameters, build the preset ranges, pass the dates to the three `_profile_*` adapters
- `database/db.py`: add date filtering to the three helpers
- `templates/profile.html`: filter bar and filtered empty state
- `static/css/profile.css`: filter bar styles, including mobile layout
- `CLAUDE.md`: note the date filter on the `GET /profile` row of the route table

## Files to create
- `tests/test_profile_date_filter.py`

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only; never build SQL with f-strings or string formatting of user input
- Passwords hashed with werkzeug
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- All SQL stays in `database/db.py`
- Keep the route thin: put date parsing and preset calculation in small helper functions
- Use `url_for('profile', ...)` for preset links, the form action and the Clear link
- Validate dates server-side with `date.fromisoformat` (accept only `YYYY-MM-DD`)
- An unparseable date, or `start_date` after `end_date`, shows a friendly message and the unfiltered data; never a 500
- Empty parameter values (`?start_date=&end_date=`) count as not provided, with no error
- Filtering never widens access: every query keeps `user_id = ?`
- No JavaScript is needed; the filter works with plain links and a form
- Currency is INR (₹), never `$`
- Do not implement the add, edit or delete expense stubs

## Definition of done
- [ ] `/profile` with no parameters shows the same totals, breakdown and rows as before
- [ ] Choosing a custom range updates the total, count, top category, breakdown and table together
- [ ] Expenses dated exactly on `start_date` or `end_date` are included
- [ ] Giving only `start_date`, or only `end_date`, filters from or up to that date
- [ ] Each preset shows the matching range and is marked as active
- [ ] The URL holds the filter, so reloading or bookmarking keeps it
- [ ] A range with no expenses shows ₹0.00, 0 expenses, the filtered empty state and a way to clear the filter
- [ ] A new user with no expenses still sees "No expenses yet"
- [ ] `?start_date=abc` and a reversed range show an error message without crashing
- [ ] A user never sees another user's expenses under any filter
- [ ] Logged-out `/profile?start_date=2026-01-01` redirects to `/login`
- [ ] The filter bar is usable at about 375px width
- [ ] `pytest` passes
- [ ] App starts on port 5001 without errors
