import re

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


def insert(user_id, date, description, amount=10.0, category="Food"):
    conn = db.get_db()
    try:
        conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, amount, category, date, description),
        )
        conn.commit()
    finally:
        conn.close()


def rendered_dates(html):
    return re.findall(r"<td>(\d{4}-\d{2}-\d{2})</td>", html)


def test_lists_seeded_transactions(client):
    login(client)
    html = client.get("/profile").get_data(as_text=True)
    assert "Electricity bill" in html
    assert "Groceries" in html
    assert "$" not in html


def test_dates_non_increasing(client):
    login(client)
    dates = rendered_dates(client.get("/profile").get_data(as_text=True))
    assert dates
    assert dates == sorted(dates, reverse=True)
    rows = db.get_recent_expenses(demo_id())
    db_dates = [r["date"] for r in rows]
    assert db_dates == sorted(db_dates, reverse=True)


def test_at_most_ten_rows(client):
    uid = demo_id()
    for i in range(8):
        insert(uid, f"2020-01-{i + 1:02d}", f"Extra {i}")
    login(client)
    dates = rendered_dates(client.get("/profile").get_data(as_text=True))
    assert len(dates) == 10


def test_none_description_renders_dash(client):
    conn = db.get_db()
    try:
        conn.execute("DELETE FROM expenses")
        conn.commit()
    finally:
        conn.close()
    insert(demo_id(), "2024-01-01", None)
    login(client)
    html = client.get("/profile").get_data(as_text=True)
    assert "<td>—</td>" in html


def test_user_never_sees_other_users_rows(client):
    db.create_user("Other", "other@example.com", "password123")
    other = db.get_user_by_email("other@example.com")["id"]
    insert(other, "2024-02-02", "Secret purchase")
    login(client)
    html = client.get("/profile").get_data(as_text=True)
    assert "Secret purchase" not in html
    client.get("/logout")
    login(client, "other@example.com", "password123")
    html = client.get("/profile").get_data(as_text=True)
    assert "Secret purchase" in html
    assert "Electricity bill" not in html
