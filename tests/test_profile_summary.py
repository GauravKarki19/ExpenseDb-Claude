import re

import pytest

from app import _profile_summary, app, format_inr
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


def test_demo_user_summary(client):
    login(client)
    html = client.get("/profile").get_data(as_text=True)
    assert "₹5,045.25" in html
    assert re.search(r'profile-stat-value">\s*8\s*<', html)
    assert re.search(r'profile-stat-value">\s*Shopping\s*<', html)
    summary = _profile_summary(db.get_user_by_email(EMAIL)["id"])
    assert summary["total"] == pytest.approx(5045.25)
    assert summary["count"] == 8
    assert summary["top_category"] == "Shopping"


def test_new_user_zero_summary(client):
    db.create_user("New Person", "new@example.com", "password123")
    login(client, "new@example.com", "password123")
    resp = client.get("/profile")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "₹0.00" in html
    assert re.search(r'profile-stat-value">\s*0\s*<', html)
    assert re.search(r'profile-stat-value">\s*—\s*<', html)
    uid = db.get_user_by_email("new@example.com")["id"]
    assert _profile_summary(uid) == {
        "total": 0,
        "count": 0,
        "top_category": None,
    }


def test_format_inr_none():
    assert format_inr(None) == "₹0.00"
