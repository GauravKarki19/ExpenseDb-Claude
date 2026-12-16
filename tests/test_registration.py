import sqlite3

import pytest
from werkzeug.security import check_password_hash

from app import app
from database import db


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    db.seed_db()


@pytest.fixture
def client():
    app.config["TESTING"] = True
    return app.test_client()


def user_count():
    conn = db.get_db()
    try:
        return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    finally:
        conn.close()


def register(client, name="Asha Rao", email="asha@example.com",
             password="password123"):
    return client.post(
        "/register",
        data={"name": name, "email": email, "password": password},
    )


def test_get_register_renders_form(client):
    resp = client.get("/register")
    assert resp.status_code == 200
    assert b"Create your account" in resp.data
    assert b"auth-error" not in resp.data


def test_valid_registration_redirects_and_stores_hash(client):
    resp = register(client)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")
    user = db.get_user_by_email("asha@example.com")
    assert user is not None
    assert user["password_hash"] != "password123"
    assert check_password_hash(user["password_hash"], "password123")


def test_success_message_shown_once(client):
    resp = client.post(
        "/register",
        data={"name": "Asha", "email": "asha@example.com",
              "password": "password123"},
        follow_redirects=True,
    )
    assert b"auth-success" in resp.data
    assert b"Account created" in resp.data
    assert b"Account created" not in client.get("/login").data


def test_duplicate_email_rejected(client):
    before = user_count()
    resp = register(client, email="demo@spendly.com")
    assert resp.status_code == 200
    assert b"already exists" in resp.data
    assert user_count() == before


def test_duplicate_email_case_and_whitespace(client):
    before = user_count()
    resp = register(client, email="  Demo@Spendly.COM ")
    assert b"already exists" in resp.data
    assert user_count() == before


def test_password_length_boundary(client):
    resp = register(client, password="1234567")
    assert b"at least 8 characters" in resp.data
    assert db.get_user_by_email("asha@example.com") is None
    assert register(client, password="12345678").status_code == 302


@pytest.mark.parametrize("name,email,message", [
    ("", "a@example.com", b"Name is required"),
    ("   ", "a@example.com", b"Name is required"),
    ("Asha", "", b"Email is required"),
    ("Asha", "foo", b"valid email"),
    ("Asha", "a@b", b"valid email"),
])
def test_invalid_input_rejected(client, name, email, message):
    before = user_count()
    resp = register(client, name=name, email=email)
    assert resp.status_code == 200
    assert message in resp.data
    assert user_count() == before


def test_fields_repopulated_but_not_password(client):
    resp = register(client, name="Asha Rao", email="asha@example.com",
                    password="short")
    assert b'value="Asha Rao"' in resp.data
    assert b'value="asha@example.com"' in resp.data
    assert b"short" not in resp.data.replace(b"Short", b"")


def test_email_stored_normalised(client):
    register(client, email="  Asha@Example.COM ")
    assert db.get_user_by_email("asha@example.com") is not None


def test_form_action_uses_url_for(client):
    resp = client.get("/register")
    assert b'action="/register"' in resp.data


def test_get_user_by_email_missing_returns_none():
    assert db.get_user_by_email("nobody@example.com") is None


def test_create_user_duplicate_raises():
    db.create_user("A", "dup@example.com", "password123")
    with pytest.raises(sqlite3.IntegrityError):
        db.create_user("B", "dup@example.com", "password123")
