"""Tests for the Analytics "coming soon" page, its route and navbar item."""

from html.parser import HTMLParser
from urllib.parse import urlsplit

import pytest
from flask import template_rendered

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


@pytest.fixture
def rendered_templates():
    names = []

    def record(sender, template, context, **extra):
        names.append(template.name)

    template_rendered.connect(record, app)
    yield names
    template_rendered.disconnect(record, app)


def login(client, email=EMAIL, password=PASSWORD):
    return client.post("/login", data={"email": email, "password": password})


class PageParser(HTMLParser):
    """Collect visible text and links, noting which links sit inside <nav>."""

    def __init__(self):
        super().__init__()
        self.links = []
        self._text = []
        self._link = None
        self._nav_depth = 0
        self._hidden_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag == "nav":
            self._nav_depth += 1
        elif tag in ("script", "style", "title"):
            self._hidden_depth += 1
        elif tag == "br":
            self.handle_data(" ")
        elif tag == "a":
            self._link = {
                "attrs": {k: v or "" for k, v in attrs},
                "in_nav": self._nav_depth > 0,
                "text": [],
            }
            self.links.append(self._link)

    def handle_endtag(self, tag):
        if tag == "nav":
            self._nav_depth -= 1
        elif tag in ("script", "style", "title"):
            self._hidden_depth -= 1
        elif tag == "a":
            self._link = None

    def handle_data(self, data):
        if self._hidden_depth:
            return
        self._text.append(data)
        if self._link is not None:
            self._link["text"].append(data)

    @property
    def text(self):
        return " ".join("".join(self._text).split())

    def nav_links(self):
        return [link for link in self.links if link["in_nav"]]


def link_text(link):
    return " ".join("".join(link["text"]).split())


def parse(response):
    parser = PageParser()
    parser.feed(response.get_data(as_text=True))
    return parser


def analytics_nav_links(page):
    return [a for a in page.nav_links() if link_text(a).lower() == "analytics"]


def is_active(link):
    classes = link["attrs"].get("class", "").split()
    return (
        any("active" in name and "inactive" not in name for name in classes)
        or link["attrs"].get("aria-current") == "page"
    )


def assert_redirects_to_login(response):
    assert response.status_code == 302
    assert urlsplit(response.headers["Location"]).path == "/login"


# --- Route and access control ---------------------------------------------


def test_logged_out_visit_to_analytics_redirects_to_login(client):
    assert_redirects_to_login(client.get("/analytics"))


def test_logged_out_visit_does_not_render_the_coming_soon_page(
    client, rendered_templates
):
    response = client.get("/analytics")
    assert "analytics.html" not in rendered_templates
    assert "transaction analytics" not in parse(response).text.lower()


def test_analytics_redirects_to_login_after_logout(client):
    login(client)
    assert client.get("/analytics").status_code == 200
    client.get("/logout")
    assert_redirects_to_login(client.get("/analytics"))


def test_logged_in_user_can_access_analytics(client):
    login(client)
    assert client.get("/analytics").status_code == 200


def test_newly_created_user_with_no_expenses_can_access_analytics(client):
    db.create_user("New Person", "new@example.com", "password123")
    login(client, "new@example.com", "password123")
    response = client.get("/analytics")
    assert response.status_code == 200
    assert "transaction analytics" in parse(response).text.lower()


def test_analytics_route_renders_analytics_template(client, rendered_templates):
    login(client)
    rendered_templates.clear()
    client.get("/analytics")
    assert "analytics.html" in rendered_templates


def test_analytics_page_uses_the_shared_layout(client, rendered_templates):
    login(client)
    rendered_templates.clear()
    response = client.get("/analytics")
    # Project convention: every page extends base.html, which has the navbar.
    source = app.jinja_env.loader.get_source(app.jinja_env, "analytics.html")[0]
    assert "base.html" in source
    assert parse(response).nav_links()


# --- Page content ----------------------------------------------------------


@pytest.mark.parametrize(
    "copy",
    [
        "COMING SOON",
        "Transaction analytics",
        "Back to transactions",
        "You can still view and manage your transactions.",
    ],
)
def test_analytics_page_shows_design_copy(client, copy):
    login(client)
    page = parse(client.get("/analytics"))
    # Case-insensitive: capitals in a design are often applied with CSS.
    assert copy.lower() in page.text.lower()


def test_back_to_transactions_links_to_profile_page(client):
    login(client)
    page = parse(client.get("/analytics"))
    back = [a for a in page.links if "back to transactions" in link_text(a).lower()]
    assert back, "no 'Back to transactions' link found"
    assert all(a["attrs"].get("href") == "/profile" for a in back)


def test_analytics_page_never_shows_dollar_sign(client):
    login(client)
    assert "$" not in parse(client.get("/analytics")).text


# --- Navbar visibility -----------------------------------------------------


@pytest.mark.parametrize("path", ["/", "/profile", "/analytics", "/terms", "/privacy"])
def test_logged_in_user_sees_analytics_in_navbar(client, path):
    login(client)
    response = client.get(path, follow_redirects=True)
    assert response.status_code == 200
    links = analytics_nav_links(parse(response))
    assert links, f"no Analytics navbar item on {path}"
    assert all(a["attrs"].get("href") == "/analytics" for a in links)


@pytest.mark.parametrize("path", ["/", "/login", "/register", "/terms", "/privacy"])
def test_logged_out_visitor_does_not_see_analytics_in_navbar(client, path):
    response = client.get(path)
    assert response.status_code == 200
    page = parse(response)
    assert page.nav_links(), "navbar not found"
    assert not analytics_nav_links(page)
    assert all(a["attrs"].get("href") != "/analytics" for a in page.links)


def test_analytics_navbar_item_disappears_after_logout(client):
    login(client)
    assert analytics_nav_links(parse(client.get("/profile")))
    client.get("/logout")
    assert not analytics_nav_links(parse(client.get("/")))


# --- Navbar active state ---------------------------------------------------


def test_analytics_navbar_item_is_active_on_analytics_page(client):
    login(client)
    links = analytics_nav_links(parse(client.get("/analytics")))
    assert links, "no Analytics navbar item"
    assert all(is_active(a) for a in links)


def test_no_other_navbar_item_is_active_on_analytics_page(client):
    login(client)
    page = parse(client.get("/analytics"))
    others = [a for a in page.nav_links() if a not in analytics_nav_links(page)]
    assert [link_text(a) for a in others if is_active(a)] == []


@pytest.mark.parametrize("path", ["/", "/profile", "/terms", "/privacy"])
def test_analytics_navbar_item_is_not_active_on_other_pages(client, path):
    login(client)
    links = analytics_nav_links(parse(client.get(path, follow_redirects=True)))
    assert links, f"no Analytics navbar item on {path}"
    assert not any(is_active(a) for a in links)
