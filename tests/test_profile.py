import pytest

from app import app
from database import db

EMAIL = "demo@spendly.com"
PASSWORD = "demo123"


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    db.seed_db()


@pytest.fixture
def client():
    app.config["TESTING"] = True
    return app.test_client()


def login(client, email=EMAIL, password=PASSWORD):
    return client.post("/login", data={"email": email, "password": password})


def demo_id():
    return db.get_user_by_email(EMAIL)["id"]


def test_profile_requires_login(client):
    resp = client.get("/profile")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")


def test_profile_renders_for_demo_user(client):
    login(client)
    resp = client.get("/profile")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Demo User" in html
    assert EMAIL in html
    assert "Member since" in html
    assert "₹5,045.25" in html
    assert "Shopping" in html
    assert "$" not in html
    assert "password_hash" not in html
    assert "pbkdf2" not in html and "scrypt" not in html


def test_new_user_sees_empty_state(client):
    db.create_user("New Person", "new@example.com", "password123")
    login(client, "new@example.com", "password123")
    resp = client.get("/profile")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "No expenses yet" in html
    assert "Electricity bill" not in html


def test_summary_for_seed_data():
    summary = db.get_expense_summary(demo_id())
    assert summary["count"] == 8
    assert summary["total"] == pytest.approx(5045.25)
    assert summary["top_category"] == "Shopping"


def test_summary_empty_user():
    uid = db.create_user("A", "a@example.com", "password123")
    assert db.get_expense_summary(uid) == {
        "total": 0,
        "count": 0,
        "top_category": None,
    }
    assert db.get_category_breakdown(uid) == []
    assert list(db.get_recent_expenses(uid)) == []


def test_breakdown_sorted_and_sums_to_100():
    breakdown = db.get_category_breakdown(demo_id())
    totals = [b["total"] for b in breakdown]
    assert totals == sorted(totals, reverse=True)
    assert sum(b["percent"] for b in breakdown) == 100


def test_recent_expenses_order_and_limit():
    uid = demo_id()
    rows = db.get_recent_expenses(uid, limit=3)
    assert len(rows) == 3
    dates = [r["date"] for r in rows]
    assert dates == sorted(dates, reverse=True)
    assert len(db.get_recent_expenses(uid)) == 8


def test_user_only_sees_own_expenses():
    other = db.create_user("Other", "other@example.com", "password123")
    conn = db.get_db()
    conn.execute(
        "INSERT INTO expenses (user_id, amount, category, date, description) "
        "VALUES (?, ?, ?, ?, ?)",
        (other, 99.0, "Food", "2026-01-01", "Secret lunch"),
    )
    conn.commit()
    conn.close()

    assert db.get_expense_summary(demo_id())["count"] == 8
    assert all(
        r["description"] != "Secret lunch"
        for r in db.get_recent_expenses(demo_id())
    )
    assert db.get_expense_summary(other)["total"] == 99.0
