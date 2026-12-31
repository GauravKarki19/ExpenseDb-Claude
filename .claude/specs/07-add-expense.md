# Spec: Add Expense

## Overview
Replace the `/expenses/add` stub with a working form that lets a logged-in user record an expense: amount, category, date and an optional description. So far the only expenses in Spendly are the seeded demo rows, so a newly registered user's profile stays empty. This is Step 7 of the Spendly roadmap. It builds on the live profile page and date filter (Steps 5 and 6) and comes before editing (Step 8) and deleting (Step 9) expenses.

## Depends on
- Step 1: Database setup (`expenses` table, `get_db()`, `CATEGORIES`)
- Step 3: Login and Logout (`session["user_id"]`, `current_user` context processor)
- Step 4: Profile page UI (`templates/profile.html`, `static/css/profile.css`)
- Step 5: Profile backend connection (the profile shows the new expense)
- Step 6: Date filter (`_parse_date()` and `_today()` in `app.py`)

## Routes
- `GET /expenses/add`: render the empty form, with the date set to today. Logged-in only; redirect to `/login` otherwise
- `POST /expenses/add`: validate input and create the expense for the current user. On success, flash a confirmation and redirect to `/profile`; on failure, re-render the form with an error message. Logged-in only; redirect to `/login` otherwise

## Database changes
No database changes. The existing `expenses` table (`user_id`, `amount`, `category`, `date`, `description`, `created_at`) is sufficient.

New helper in `database/db.py`:
- `create_expense(user_id, amount, category, date, description=None)`: insert the row and return the new expense id

## Form fields and validation

| Field | Input | Rules |
|---|---|---|
| `amount` | number, step `0.01` | Required; a finite number greater than 0 and at most 1,00,00,000; at most 2 decimal places |
| `category` | select | Required; must be one of `CATEGORIES` |
| `date` | date | Required; `YYYY-MM-DD`; not later than `_today()` |
| `description` | text | Optional; stripped; at most 200 characters; stored as `NULL` when blank |

All rules are enforced on the server. HTML attributes (`required`, `min`, `max`, `maxlength`) are a convenience only.

## Templates
- **Create:** `templates/add_expense.html`
  - Extends `base.html`; loads `add_expense.css` through `{% block head %}`
  - Labelled fields for amount (₹), category, date and description
  - A "Save expense" button and a "Cancel" link to `url_for('profile')`
  - An error message area; all entered values stay filled in after an error
- **Modify:** `templates/profile.html`
  - An "Add expense" link to `url_for('add_expense')`, visible whether or not the user has expenses

## Files to change
- `app.py`: implement `GET` and `POST` on `/expenses/add`, with a small validation helper; remove the raw string return
- `database/db.py`: add `create_expense()`
- `templates/profile.html`: add the "Add expense" link
- `static/css/profile.css`: style the "Add expense" link, including mobile layout
- `CLAUDE.md`: mark `GET /expenses/add` as implemented and note that it also accepts `POST`

## Files to create
- `templates/add_expense.html`
- `static/css/add_expense.css`
- `tests/test_add_expense.py`

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- All SQL stays in `database/db.py`
- Keep the route thin: put validation in a helper function, as `validate_registration()` does
- Take `user_id` from the session only, never from the form or query string
- If the session user no longer exists, clear the session and redirect to `/login`, as `/profile` does
- Redirect after a successful `POST`, so reloading does not create a duplicate
- Use `url_for()` for every internal link, form action and redirect
- Use `abort()` for HTTP errors, not raw string returns
- Invalid input re-renders the form with a friendly message; never a 500
- Reject `nan` and `inf` as amounts (`float()` accepts both)
- Currency is INR (₹), never `$`
- No JavaScript is needed
- Do not implement the edit or delete expense stubs
- CSRF protection is out of scope: no form in the app has it yet

## Definition of done
- [ ] Logged-out `GET` and `POST` `/expenses/add` redirect to `/login` and create nothing
- [ ] A logged-in user sees the form with today's date filled in and all seven categories
- [ ] The profile page has an "Add expense" link, including for a user with no expenses
- [ ] Submitting valid input redirects to `/profile` with a success message
- [ ] The new expense appears in the recent expenses table, and the total, count, top category and breakdown update
- [ ] The amount displays with `₹` and two decimals
- [ ] A blank description is accepted and shows as "—"
- [ ] A missing, zero, negative, non-numeric, `nan`, `inf`, too large or three-decimal amount is rejected
- [ ] A category outside the list is rejected
- [ ] A missing, badly formatted or future date is rejected
- [ ] A description over 200 characters is rejected
- [ ] After any error, the entered values stay filled in and no row is created
- [ ] Reloading the profile page after saving does not add the expense again
- [ ] One user's new expense never appears on another user's profile
- [ ] The form is usable at about 375px width
- [ ] `pytest` passes
- [ ] App starts on port 5001 without errors
