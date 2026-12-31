import sqlite3
from datetime import date
from pathlib import Path

from werkzeug.security import generate_password_hash

DB_PATH = Path(__file__).resolve().parent.parent / "expense_tracker.db"

CATEGORIES = (
    "Food",
    "Transport",
    "Bills",
    "Health",
    "Entertainment",
    "Shopping",
    "Other",
)

# Fixed SQL text; the bounds are always passed as parameters.
_DATE_RANGE = " AND (? IS NULL OR date >= ?) AND (? IS NULL OR date <= ?)"


def _range_params(user_id, start_date, end_date):
    return (user_id, start_date, start_date, end_date, end_date)


def get_db():
    """Return a SQLite connection with dict-like rows and FK enforcement."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create all tables if they do not already exist."""
    conn = get_db()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                name          TEXT NOT NULL,
                email         TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at    TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS expenses (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     INTEGER NOT NULL REFERENCES users(id),
                amount      REAL NOT NULL,
                category    TEXT NOT NULL,
                date        TEXT NOT NULL,
                description TEXT,
                created_at  TEXT DEFAULT (datetime('now'))
            );
            """
        )
        conn.commit()
    finally:
        conn.close()


def get_user_by_email(email):
    """Return the user row matching email, or None."""
    conn = get_db()
    try:
        return conn.execute(
            "SELECT * FROM users WHERE email = ?", (email,)
        ).fetchone()
    finally:
        conn.close()


def get_user_by_id(user_id):
    """Return the user row matching user_id, or None."""
    conn = get_db()
    try:
        return conn.execute(
            "SELECT * FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    finally:
        conn.close()


def create_user(name, email, password):
    """Insert a user with a hashed password and return the new id.

    Raises sqlite3.IntegrityError if the email already exists.
    """
    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            (name, email, generate_password_hash(password)),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def create_expense(user_id, amount, category, date, description=None):
    """Insert an expense for a user and return the new id."""
    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, amount, category, date, description),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def get_expense_summary(user_id, start_date=None, end_date=None):
    """Return total, count and top category of a user's expenses.

    Optional YYYY-MM-DD bounds are inclusive.
    """
    params = _range_params(user_id, start_date, end_date)
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS count "
            "FROM expenses WHERE user_id = ?" + _DATE_RANGE,
            params,
        ).fetchone()
        top = conn.execute(
            "SELECT category FROM expenses WHERE user_id = ?" + _DATE_RANGE
            + " GROUP BY category ORDER BY SUM(amount) DESC, category LIMIT 1",
            params,
        ).fetchone()
        return {
            "total": row["total"],
            "count": row["count"],
            "top_category": top["category"] if top else None,
        }
    finally:
        conn.close()


def get_category_breakdown(user_id, start_date=None, end_date=None):
    """Return [{category, total, percent}] ordered by total descending.

    Percentages are whole numbers that sum to 100 (largest remainder).
    Optional YYYY-MM-DD bounds are inclusive.
    """
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT category, SUM(amount) AS total FROM expenses "
            "WHERE user_id = ?" + _DATE_RANGE
            + " GROUP BY category ORDER BY total DESC, category",
            _range_params(user_id, start_date, end_date),
        ).fetchall()
    finally:
        conn.close()

    grand_total = sum(r["total"] for r in rows)
    if not grand_total:  # nothing to apportion
        return [
            {"category": r["category"], "total": r["total"], "percent": 0}
            for r in rows
        ]
    shares = [r["total"] / grand_total * 100 for r in rows]
    percents = [int(share) for share in shares]
    by_remainder = sorted(
        range(len(rows)), key=lambda i: shares[i] - percents[i], reverse=True
    )
    for i in by_remainder[: 100 - sum(percents)]:
        percents[i] += 1

    return [
        {"category": r["category"], "total": r["total"], "percent": percent}
        for r, percent in zip(rows, percents)
    ]


def get_recent_expenses(user_id, limit=10, start_date=None, end_date=None):
    """Return a user's newest expenses first (by date, then id).

    Optional YYYY-MM-DD bounds are inclusive.
    """
    conn = get_db()
    try:
        return conn.execute(
            "SELECT id, amount, category, date, description FROM expenses "
            "WHERE user_id = ?" + _DATE_RANGE
            + " ORDER BY date DESC, id DESC LIMIT ?",
            _range_params(user_id, start_date, end_date) + (limit,),
        ).fetchall()
    finally:
        conn.close()


def seed_db():
    """Insert a demo user and sample expenses, only if no users exist."""
    conn = get_db()
    try:
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
            return

        cur = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            ("Demo User", "demo@spendly.com", generate_password_hash("demo123")),
        )
        user_id = cur.lastrowid

        today = date.today()
        samples = [
            (1, 1200.00, "Bills", "Electricity bill"),
            (2, 350.50, "Food", "Groceries"),
            (4, 120.00, "Transport", "Metro card recharge"),
            (6, 450.00, "Health", "Pharmacy"),
            (9, 600.00, "Entertainment", "Movie night"),
            (12, 1899.00, "Shopping", "T-shirt"),
            (15, 275.75, "Food", "Dinner out"),
            (20, 150.00, "Other", "Miscellaneous"),
        ]
        rows = [
            (
                user_id,
                amount,
                category,
                today.replace(day=min(day, today.day)).isoformat(),
                description,
            )
            for day, amount, category, description in samples
        ]
        conn.executemany(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            rows,
        )
        conn.commit()
    finally:
        conn.close()
