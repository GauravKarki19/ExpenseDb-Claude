import pytest

from app import app, _profile_breakdown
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


def test_demo_breakdown_shape():
    breakdown = _profile_breakdown(demo_id())
    assert len(breakdown) == 7
    assert breakdown[0]["category"] == "Shopping"
    totals = [b["total"] for b in breakdown]
    assert totals == sorted(totals, reverse=True)
    assert sum(b["percent"] for b in breakdown) == 100
    assert all(isinstance(b["percent"], int) for b in breakdown)
    assert all({"category", "total", "percent"} <= set(b) for b in breakdown)


def test_empty_user_breakdown_and_page(client):
    uid = db.create_user("New Person", "new@example.com", "password123")
    assert _profile_breakdown(uid) == []
    login(client, "new@example.com", "password123")
    resp = client.get("/profile")
    assert resp.status_code == 200
    assert "No expenses yet" in resp.get_data(as_text=True)


def test_page_uses_rupee_not_dollar(client):
    login(client)
    html = client.get("/profile").get_data(as_text=True)
    assert "₹" in html
    assert "$" not in html
