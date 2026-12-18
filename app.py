import os
import re
import sqlite3
from datetime import datetime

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
    return f"₹{amount:,.2f}"


@app.template_filter("member_since")
def format_member_since(created_at):
    try:
        return datetime.strptime(created_at, "%Y-%m-%d %H:%M:%S").strftime(
            "%b %Y"
        )
    except (TypeError, ValueError):
        return "—"


# TEMP: hardcoded sample data to preview the profile UI without logging in.
# Enabled only when SPENDLY_PROFILE_PREVIEW=1 — remove before merging.
PREVIEW_DATA = {
    "user": {
        "name": "Aarav Sharma",
        "email": "aarav@example.com",
        "created_at": "2026-03-14 10:00:00",
    },
    "summary": {"total": 18452.75, "count": 12, "top_category": "Shopping"},
    "breakdown": [
        {"category": "Shopping", "total": 6899.00, "percent": 37},
        {"category": "Bills", "total": 4200.00, "percent": 23},
        {"category": "Food", "total": 3150.50, "percent": 17},
        {"category": "Entertainment", "total": 2000.00, "percent": 11},
        {"category": "Transport", "total": 1203.25, "percent": 7},
        {"category": "Health", "total": 1000.00, "percent": 5},
    ],
    "expenses": [
        {"date": "2026-12-18", "description": "Sneakers", "category": "Shopping", "amount": 3499.00},
        {"date": "2026-12-16", "description": "Electricity bill", "category": "Bills", "amount": 1800.00},
        {"date": "2026-12-15", "description": "Dinner out", "category": "Food", "amount": 875.75},
        {"date": "2026-12-12", "description": "Movie night", "category": "Entertainment", "amount": 600.00},
        {"date": "2026-12-10", "description": "Metro card recharge", "category": "Transport", "amount": 300.00},
        {"date": "2026-12-08", "description": "Pharmacy", "category": "Health", "amount": 450.00},
        {"date": "2026-12-05", "description": None, "category": "Food", "amount": 220.50},
    ],
}


@app.route("/profile")
def profile():
    if os.environ.get("SPENDLY_PROFILE_PREVIEW") == "1":
        return render_template("profile.html", **PREVIEW_DATA)

    user_id = session.get("user_id")
    if user_id is None:
        return redirect(url_for("login"))

    user = get_user_by_id(user_id)
    if user is None:
        session.clear()
        return redirect(url_for("login"))

    return render_template(
        "profile.html",
        user=user,
        summary=get_expense_summary(user_id),
        breakdown=get_category_breakdown(user_id),
        expenses=get_recent_expenses(user_id),
    )


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/expenses/add")
def add_expense():
    return "Add expense — coming in Step 7"


@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    app.run(debug=True, port=5001)
