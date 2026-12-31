import os
import re
import sqlite3
from datetime import date, datetime, timedelta

from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from database.db import (  # noqa: F401
    CATEGORIES,
    create_expense,
    create_user,
    get_category_breakdown,
    get_db,
    get_expense_summary,
    get_recent_expenses,
    get_user_by_email,
    get_user_by_id,
    init_db,
    seed_db,
)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-me")

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD_LENGTH = 8
ISO_DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
# Plain digits only: rejects signs, exponents, "nan" and "inf"
AMOUNT_PATTERN = re.compile(r"[0-9]+(\.[0-9]{1,2})?|\.[0-9]{1,2}")
MAX_AMOUNT = 10_000_000
MAX_DESCRIPTION_LENGTH = 200

with app.app_context():
    init_db()
    seed_db()


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


def validate_registration(name, email, password):
    """Return an error message for invalid registration input, else None."""
    if not name:
        return "Name is required."
    if not email:
        return "Email is required."
    if not EMAIL_PATTERN.match(email):
        return "Please enter a valid email address."
    if len(password) < MIN_PASSWORD_LENGTH:
        return "Password must be at least 8 characters."
    return None


@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id") is not None:
        return redirect(url_for("profile"))

    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    error = validate_registration(name, email, password)
    if error is None:
        if get_user_by_email(email) is not None:
            error = "An account with that email already exists."
        else:
            try:
                create_user(name, email, password)
            except sqlite3.IntegrityError:
                error = "An account with that email already exists."

    if error:
        return render_template(
            "register.html", error=error, name=name, email=email
        )

    flash("Account created! Please sign in.", "success")
    return redirect(url_for("login"))


@app.context_processor
def inject_current_user():
    user_id = session.get("user_id")
    if user_id is None:
        return {"current_user": None}
    user = get_user_by_id(user_id)
    if user is None:
        session.clear()
    return {"current_user": user}


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id") is not None:
        return redirect(url_for("profile"))

    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    if not email or not password:
        error = "Email and password are required."
    else:
        user = get_user_by_email(email)
        if user is None or not check_password_hash(
            user["password_hash"], password
        ):
            error = "Invalid email or password."
        else:
            session.clear()
            session["user_id"] = user["id"]
            flash(f"Welcome back, {user['name']}!", "success")
            return redirect(url_for("profile"))

    return render_template("login.html", error=error, email=email)


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("landing"))


@app.template_filter("inr")
def format_inr(amount):
    return f"₹{(amount or 0):,.2f}"


@app.template_filter("member_since")
def format_member_since(created_at):
    try:
        return datetime.strptime(created_at, "%Y-%m-%d %H:%M:%S").strftime(
            "%b %Y"
        )
    except (TypeError, ValueError):
        return "—"


# ------------------------------------------------------------------ #
# Profile date filter                                                 #
# ------------------------------------------------------------------ #

def _today():
    return date.today()


def _parse_date(raw):
    """Parse YYYY-MM-DD, returning None for blank input.

    Raises ValueError for anything else.
    """
    value = raw.strip()
    if not value:
        return None
    # fromisoformat alone would also accept forms such as 20260101
    if not ISO_DATE_PATTERN.fullmatch(value):
        raise ValueError(value)
    return date.fromisoformat(value)


def _parse_date_filter(args):
    """Return (start_date, end_date, error) from the query parameters."""
    try:
        start = _parse_date(args.get("start_date", ""))
        end = _parse_date(args.get("end_date", ""))
    except ValueError:
        return None, None, "Enter dates as YYYY-MM-DD."
    if start and end and start > end:
        return None, None, "Start date must be on or before end date."
    return (
        start.isoformat() if start else None,
        end.isoformat() if end else None,
        None,
    )


def _shift_month(first, months):
    """Return the first day of the month `months` away from `first`."""
    year, month = divmod(first.year * 12 + first.month - 1 + months, 12)
    return date(year, month + 1, 1)


def _date_presets(today):
    """Return (label, start_date, end_date) for each preset."""
    first = today.replace(day=1)
    month_end = _shift_month(first, 1) - timedelta(days=1)
    return [
        ("All time", None, None),
        ("This month", first.isoformat(), month_end.isoformat()),
        (
            "Last month",
            _shift_month(first, -1).isoformat(),
            (first - timedelta(days=1)).isoformat(),
        ),
        (
            "Last 3 months",
            _shift_month(first, -2).isoformat(),
            month_end.isoformat(),
        ),
    ]


def _filter_context(user_id, args, start_date, end_date, count):
    """Return the template values that drive the filter bar."""
    presets = [
        {
            "label": label,
            "start_date": start,
            "end_date": end,
            "active": (start, end) == (start_date, end_date),
        }
        for label, start, end in _date_presets(_today())
    ]
    is_filtered = start_date is not None or end_date is not None
    has_expenses = count > 0 or (
        is_filtered and _profile_summary(user_id)["count"] > 0
    )
    return {
        "presets": presets,
        "has_expenses": has_expenses,
        "start_value": args.get("start_date", "").strip(),
        "end_value": args.get("end_date", "").strip(),
    }


# === SECTION A: transaction history ===
def _profile_transactions(user_id, start_date=None, end_date=None):
    """Return the user's recent expenses, newest first."""
    return get_recent_expenses(
        user_id, limit=10, start_date=start_date, end_date=end_date
    )
# === END SECTION A ===


# === SECTION B: summary stats ===
def _profile_summary(user_id, start_date=None, end_date=None):
    """Return total, count and top category for the user."""
    summary = get_expense_summary(user_id, start_date, end_date) or {}
    return {
        "total": summary.get("total") or 0,
        "count": summary.get("count") or 0,
        "top_category": summary.get("top_category") or None,
    }
# === END SECTION B ===


# === SECTION C: category breakdown ===
def _profile_breakdown(user_id, start_date=None, end_date=None):
    """Return the user's per-category totals with percentages."""
    return list(get_category_breakdown(user_id, start_date, end_date))
# === END SECTION C ===


@app.route("/profile")
def profile():
    user_id = session.get("user_id")
    if user_id is None:
        return redirect(url_for("login"))

    user = get_user_by_id(user_id)
    if user is None:
        session.clear()
        return redirect(url_for("login"))

    start_date, end_date, error = _parse_date_filter(request.args)
    summary = _profile_summary(user_id, start_date, end_date)

    return render_template(
        "profile.html",
        user=user,
        summary=summary,
        breakdown=_profile_breakdown(user_id, start_date, end_date),
        expenses=_profile_transactions(user_id, start_date, end_date),
        error=error,
        **_filter_context(
            user_id, request.args, start_date, end_date, summary["count"]
        ),
    )


def validate_expense(amount, category, expense_date, description):
    """Return an error message for invalid expense input, else None."""
    if not amount:
        return "Amount is required."
    if not AMOUNT_PATTERN.fullmatch(amount):
        return "Enter the amount as a number with up to 2 decimal places."
    if float(amount) <= 0:
        return "Amount must be greater than 0."
    if float(amount) > MAX_AMOUNT:
        return "Amount must be at most ₹1,00,00,000."
    if category not in CATEGORIES:
        return "Please choose a category."
    try:
        parsed = _parse_date(expense_date)
    except ValueError:
        return "Enter the date as YYYY-MM-DD."
    if parsed is None:
        return "Date is required."
    if parsed > _today():
        return "Date cannot be in the future."
    if len(description) > MAX_DESCRIPTION_LENGTH:
        return "Description must be 200 characters or fewer."
    return None


def _render_expense_form(**values):
    """Render the add expense form with the given field values."""
    return render_template(
        "add_expense.html",
        categories=CATEGORIES,
        today=_today().isoformat(),
        **values,
    )


@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    user_id = session.get("user_id")
    if user_id is None:
        return redirect(url_for("login"))

    if get_user_by_id(user_id) is None:
        session.clear()
        return redirect(url_for("login"))

    if request.method == "GET":
        return _render_expense_form(expense_date=_today().isoformat())

    amount = request.form.get("amount", "").strip()
    category = request.form.get("category", "")
    expense_date = request.form.get("date", "")
    description = request.form.get("description", "").strip()

    error = validate_expense(amount, category, expense_date, description)
    if error:
        return _render_expense_form(
            error=error,
            amount=amount,
            category=category,
            expense_date=expense_date,
            description=description,
        )

    create_expense(
        user_id,
        float(amount),
        category,
        _parse_date(expense_date).isoformat(),
        description or None,
    )
    flash("Expense added.", "success")
    return redirect(url_for("profile"))


@app.route("/analytics")
def analytics():
    user_id = session.get("user_id")
    if user_id is None:
        return redirect(url_for("login"))

    if get_user_by_id(user_id) is None:
        session.clear()
        return redirect(url_for("login"))

    return render_template("analytics.html")


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    app.run(debug=True, port=5001)
