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


def user_id_in_session(client):
    with client.session_transaction() as sess:
        return sess.get("user_id")


def test_get_login_renders_form(client):
    resp = client.get("/login")
    assert resp.status_code == 200
    assert b"Welcome back" in resp.data
    assert b"auth-error" not in resp.data
    assert b'action="/login"' in resp.data


def test_valid_login_redirects_and_sets_session(client):
    resp = login(client)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/profile")
    assert user_id_in_session(client) == db.get_user_by_email(EMAIL)["id"]


def test_wrong_password_and_unknown_email_same_error(client):
    bad_pw = login(client, password="wrongpass")
    unknown = login(client, email="nobody@example.com")
    for resp in (bad_pw, unknown):
        assert resp.status_code == 200
        assert b"Invalid email or password." in resp.data
    assert user_id_in_session(client) is None


def test_email_case_and_whitespace_normalised(client):
    resp = login(client, email="  Demo@Spendly.COM ")
    assert resp.status_code == 302
    assert user_id_in_session(client) is not None


@pytest.mark.parametrize(
    "email,password",
    [("", PASSWORD), (EMAIL, ""), ("", ""), ("   ", PASSWORD)],
)
def test_empty_fields_rejected(client, email, password):
    resp = login(client, email=email, password=password)
    assert resp.status_code == 200
    assert b"auth-error" in resp.data
    assert user_id_in_session(client) is None


def test_email_repopulated_password_not(client):
    resp = login(client, password="wrongpass")
    assert b'value="demo@spendly.com"' in resp.data
    assert b"wrongpass" not in resp.data


def test_navbar_after_login(client):
    login(client)
    resp = client.get("/terms")
    assert b"Demo User" in resp.data
    assert b"Sign out" in resp.data
    assert b"Get started" not in resp.data


def test_login_shows_welcome_flash_once(client):
    login(client)
    first = client.get("/terms")
    second = client.get("/terms")
    assert b"Welcome back, Demo User!" in first.data
    assert b"Welcome back" not in second.data


@pytest.mark.parametrize("method", ["get", "post"])
def test_logged_in_login_redirects_to_profile(client, method):
    login(client)
    resp = getattr(client, method)("/login")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/profile")


def test_logout_clears_session_and_redirects(client):
    login(client)
    resp = client.get("/logout")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/")
    assert user_id_in_session(client) is None
    page = client.get("/")
    assert b"You have been signed out." in page.data
    assert b"Sign in" in page.data
    assert b"Get started" in page.data
    assert b"Sign out" not in page.data


def test_logout_when_logged_out_is_harmless(client):
    resp = client.get("/logout")
    assert resp.status_code == 302


def test_stale_user_id_is_cleared(client):
    with client.session_transaction() as sess:
        sess["user_id"] = 99999
    resp = client.get("/terms")
    assert resp.status_code == 200
    assert b"Sign in" in resp.data
    assert user_id_in_session(client) is None


def test_login_discards_other_session_keys(client):
    with client.session_transaction() as sess:
        sess["junk"] = "x"
    login(client)
    with client.session_transaction() as sess:
        assert "junk" not in sess


def test_get_user_by_id():
    user = db.get_user_by_email(EMAIL)
    assert db.get_user_by_id(user["id"])["email"] == EMAIL
    assert db.get_user_by_id(99999) is None


def test_injection_style_email_rejected(client):
    resp = login(client, email="' OR '1'='1")
    assert resp.status_code == 200
    assert b"Invalid email or password." in resp.data
    assert user_id_in_session(client) is None


@pytest.mark.parametrize("method", ["get", "post"])
def test_logged_in_register_redirects_to_profile(client, method):
    login(client)
    resp = getattr(client, method)("/register")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/profile")
