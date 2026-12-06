import sqlite3
from datetime import date

import pytest
from werkzeug.security import check_password_hash

from database import db


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")


def query(sql, params=()):
    conn = db.get_db()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def test_get_db_row_factory_and_foreign_keys():
    conn = db.get_db()
    try:
        assert conn.row_factory is sqlite3.Row
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        conn.close()


def test_init_db_creates_tables_and_is_repeatable():
    db.init_db()
    db.init_db()
    names = {r["name"] for r in query("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"users", "expenses"} <= names
    user_cols = {r["name"] for r in query("PRAGMA table_info(users)")}
    expense_cols = {r["name"] for r in query("PRAGMA table_info(expenses)")}
    assert user_cols == {"id", "name", "email", "password_hash", "created_at"}
    assert expense_cols == {
        "id", "user_id", "amount", "category", "date", "description", "created_at",
    }


def test_seed_inserts_demo_data():
    db.init_db()
    db.seed_db()
    users = query("SELECT * FROM users")
    assert len(users) == 1
    assert users[0]["email"] == "demo@spendly.com"
    assert users[0]["password_hash"] != "demo123"
    assert check_password_hash(users[0]["password_hash"], "demo123")
    expenses = query("SELECT * FROM expenses")
    assert len(expenses) == 8
    assert all(e["user_id"] == users[0]["id"] for e in expenses)
    assert {e["category"] for e in expenses} == set(db.CATEGORIES)


def test_seed_dates_valid_and_not_in_future():
    db.init_db()
    db.seed_db()
    today = date.today()
    for row in query("SELECT date FROM expenses"):
        parsed = date.fromisoformat(row["date"])
        assert (parsed.year, parsed.month) == (today.year, today.month)
        assert parsed <= today


@pytest.mark.parametrize("day", [1, 31])
def test_seed_dates_at_month_edges(monkeypatch, day):
    class FakeDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 7, day)

    monkeypatch.setattr(db, "date", FakeDate)
    db.init_db()
    db.seed_db()
    for row in query("SELECT date FROM expenses"):
        parsed = date.fromisoformat(row["date"])
        assert parsed.month == 7
        assert parsed.day <= day


def test_seed_is_idempotent():
    db.init_db()
    db.seed_db()
    db.seed_db()
    assert query("SELECT COUNT(*) AS c FROM users")[0]["c"] == 1
    assert query("SELECT COUNT(*) AS c FROM expenses")[0]["c"] == 8


def test_duplicate_email_rejected():
    db.init_db()
    db.seed_db()
    conn = db.get_db()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                ("Other", "demo@spendly.com", "x"),
            )
    finally:
        conn.close()


def test_invalid_user_id_rejected():
    db.init_db()
    conn = db.get_db()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO expenses (user_id, amount, category, date) VALUES (?, ?, ?, ?)",
                (9999, 10.0, "Food", "2026-01-01"),
            )
    finally:
        conn.close()
