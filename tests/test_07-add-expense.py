"""Tests for .claude/specs/07-add-expense.md."""

import re
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

import pytest

import app as app_module
from app import app
from database import db

EMAIL = "new@example.com"
PASSWORD = "password123"
OTHER_EMAIL = "other@example.com"
DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"
ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 3, 15)
URL = "/expenses/add"
VOID_TAGS = {"input", "br", "img", "meta", "link", "hr"}


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    db.seed_db()


@pytest.fixture
def client():
    app.config["TESTING"] = True
    return app.test_client()


@pytest.fixture(autouse=True)
def frozen_today(monkeypatch):
    monkeypatch.setattr(app_module, "_today", lambda: TODAY)


@pytest.fixture
def user_id():
    return db.create_user("New Person", EMAIL, PASSWORD)


@pytest.fixture
def user_client(client, user_id):
    login(client)
    return client


# ---------------------------------------------------------------- helpers


def login(client, email=EMAIL, password=PASSWORD):
    client.post("/login", data={"email": email, "password": password})
    # Consume the one-time login flash.
    client.get("/profile")


def form_data(**overrides):
    data = {
        "amount": "123.45",
        "category": db.CATEGORIES[0],
        "date": "2026-03-10",
        "description": "Team lunch",
    }
    data.update(overrides)
    return {k: v for k, v in data.items() if v is not None}


def expense_rows(user_id=None):
    conn = db.get_db()
    try:
        if user_id is None:
            rows = conn.execute("SELECT * FROM expenses ORDER BY id").fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM expenses WHERE user_id = ? ORDER BY id",
                (user_id,),
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def html_of(client, url):
    resp = client.get(url)
    assert resp.status_code == 200
    return resp.get_data(as_text=True)


def path_of(resp):
    return urlsplit(resp.headers["Location"]).path


class Page(HTMLParser):
    """Collects the form controls, links, labels and visible text."""

    def __init__(self, html):
        super().__init__()
        self.inputs = {}
        self.selects = {}
        self.textareas = {}
        self.links = []
        self.forms = []
        self.labels = []
        self.buttons = []
        self.stylesheets = []
        self.texts = []
        self._stack = []
        self._select = None
        self._textarea = None
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = {k: (v or "") for k, v in attrs}
        if tag == "input":
            self.inputs[attrs.get("name")] = attrs
        elif tag == "select":
            self._select = attrs.get("name")
            self.selects[self._select] = []
        elif tag == "option" and self._select:
            self.selects[self._select].append(dict(attrs, text=""))
        elif tag == "textarea":
            self._textarea = attrs.get("name")
            self.textareas[self._textarea] = ""
        elif tag == "a":
            self.links.append(dict(attrs, text=""))
        elif tag == "form":
            self.forms.append(attrs)
        elif tag == "label":
            self.labels.append(dict(attrs, text="", controls=[]))
        elif tag == "button":
            self.buttons.append("")
        elif tag == "link" and attrs.get("rel") == "stylesheet":
            self.stylesheets.append(attrs.get("href", ""))
        if tag in ("input", "select", "textarea") and "label" in self._stack:
            self.labels[-1]["controls"].append(attrs.get("name"))
        if tag not in VOID_TAGS:
            self._stack.append(tag)

    def handle_endtag(self, tag):
        if tag == "select":
            self._select = None
        elif tag == "textarea":
            self._textarea = None
        while tag in self._stack:
            if self._stack.pop() == tag:
                break

    def handle_data(self, data):
        if "script" in self._stack or "style" in self._stack:
            return
        if self._textarea:
            self.textareas[self._textarea] += data
            return
        if "option" in self._stack and self._select:
            self.selects[self._select][-1]["text"] += data.strip()
        if "a" in self._stack:
            self.links[-1]["text"] += data.strip()
        if "label" in self._stack:
            self.labels[-1]["text"] += data
        if "button" in self._stack:
            self.buttons[-1] += data.strip()
        if data.strip():
            self.texts.append(" ".join(data.split()))

    def value(self, name):
        if name in self.textareas:
            return self.textareas[name]
        if name in self.selects:
            chosen = [o for o in self.selects[name] if "selected" in o]
            assert len(chosen) == 1, f"expected one selected option in {name}"
            return chosen[0].get("value", chosen[0]["text"])
        return self.inputs[name].get("value", "")

    def categories(self):
        values = [o.get("value", o["text"]) for o in self.selects["category"]]
        return [v for v in values if v]


def assert_rejected(client, data):
    """The form is re-rendered with a message and no row is created."""
    before = expense_rows()
    blank_text = set(Page(html_of(client, URL)).texts)

    resp = client.post(URL, data=data)

    assert resp.status_code in (200, 400, 422)
    html = resp.get_data(as_text=True)
    page = Page(html)
    assert "amount" in page.inputs, "the form was not re-rendered"
    new_text = [t for t in page.texts if t not in blank_text]
    assert new_text, "no error message was shown"
    assert "$" not in html
    assert expense_rows() == before
    return page


def table_row_containing(html, needle):
    matches = [
        row for row in re.findall(r"<tr\b.*?</tr>", html, re.S) if needle in row
    ]
    assert len(matches) == 1, f"expected one table row containing {needle}"
    return matches[0]


def stat_values(html):
    return re.findall(r'profile-stat-value">\s*(.*?)\s*<', html, re.S)


# ---------------------------------------------------------------- access


def test_logged_out_get_redirects_to_login(client):
    resp = client.get(URL)
    assert resp.status_code == 302
    assert path_of(resp) == "/login"


@pytest.mark.parametrize("data", [form_data(), {}, form_data(amount="-1")])
def test_logged_out_post_redirects_to_login_and_creates_nothing(client, data):
    before = expense_rows()
    resp = client.post(URL, data=data)
    assert resp.status_code == 302
    assert path_of(resp) == "/login"
    assert expense_rows() == before


@pytest.mark.parametrize("method", ["get", "post"])
def test_missing_session_user_is_logged_out_and_redirected(
    user_client, user_id, method
):
    conn = db.get_db()
    conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    conn.commit()
    conn.close()
    before = expense_rows()

    if method == "get":
        resp = user_client.get(URL)
    else:
        resp = user_client.post(URL, data=form_data())

    assert resp.status_code == 302
    assert path_of(resp) == "/login"
    with user_client.session_transaction() as session:
        assert "user_id" not in session
    assert expense_rows() == before


# ---------------------------------------------------------------- the form


def test_form_date_defaults_to_today(user_client):
    page = Page(html_of(user_client, URL))
    assert page.inputs["date"]["type"] == "date"
    assert page.value("date") == "2026-03-15"


def test_form_offers_all_seven_categories(user_client):
    page = Page(html_of(user_client, URL))
    assert len(db.CATEGORIES) == 7
    assert page.categories() == list(db.CATEGORIES)


def test_form_is_empty_apart_from_date(user_client):
    page = Page(html_of(user_client, URL))
    assert page.value("amount") == ""
    assert page.value("description") == ""


def test_amount_is_a_number_input_with_paise_step(user_client):
    amount = Page(html_of(user_client, URL)).inputs["amount"]
    assert amount["type"] == "number"
    assert amount["step"] == "0.01"


def test_form_posts_to_the_add_expense_url(user_client):
    forms = Page(html_of(user_client, URL)).forms
    assert any(
        f.get("method", "").lower() == "post" and f.get("action") == URL
        for f in forms
    )


@pytest.mark.parametrize("field", ["amount", "category", "date", "description"])
def test_every_field_has_a_label(user_client, field):
    html = html_of(user_client, URL)
    tag = re.search(
        rf'<(?:input|select|textarea)\b[^>]*\bname="{field}"[^>]*>', html
    )
    assert tag, f"no control named {field}"
    control_id = re.search(r'\bid="([^"]+)"', tag.group())
    assert any(
        field in label["controls"]
        or (control_id and label.get("for") == control_id.group(1))
        for label in Page(html).labels
    )


def test_amount_label_shows_rupee_sign(user_client):
    html = html_of(user_client, URL)
    assert any("₹" in label["text"] for label in Page(html).labels)
    assert "$" not in html


def test_form_has_save_button_and_cancel_link(user_client):
    page = Page(html_of(user_client, URL))
    assert "Save expense" in page.buttons
    assert any(
        a["text"] == "Cancel" and a.get("href") == "/profile" for a in page.links
    )


def test_form_extends_base_layout_and_loads_its_stylesheet(user_client):
    sheets = Page(html_of(user_client, URL)).stylesheets
    assert any("css/style.css" in href for href in sheets)
    assert any("css/add_expense.css" in href for href in sheets)


def test_stylesheet_uses_no_hardcoded_hex_colours():
    css = (ROOT / "static" / "css" / "add_expense.css").read_text("utf-8")
    assert re.findall(r":[^;{}]*(#[0-9a-fA-F]{3,8})\b", css) == []


# ---------------------------------------------------------------- profile link


def test_profile_has_add_link_for_user_with_no_expenses(user_client):
    links = Page(html_of(user_client, "/profile")).links
    assert any(
        a.get("href") == URL and "Add expense" in a["text"] for a in links
    )


def test_profile_has_add_link_for_user_with_expenses(client):
    login(client, DEMO_EMAIL, DEMO_PASSWORD)
    links = Page(html_of(client, "/profile")).links
    assert any(
        a.get("href") == URL and "Add expense" in a["text"] for a in links
    )


# ---------------------------------------------------------------- success


def test_valid_post_redirects_to_profile(user_client):
    resp = user_client.post(URL, data=form_data())
    assert resp.status_code in (302, 303)
    assert path_of(resp) == "/profile"


def test_valid_post_flashes_a_confirmation_shown_on_profile(user_client):
    user_client.post(URL, data=form_data())
    with user_client.session_transaction() as session:
        flashes = [message for _, message in session.get("_flashes", [])]
    assert len(flashes) == 1
    assert flashes[0] in Page(html_of(user_client, "/profile")).texts


def test_valid_post_stores_one_row_for_the_current_user(user_client, user_id):
    before = len(expense_rows())
    user_client.post(URL, data=form_data())
    assert len(expense_rows()) == before + 1
    (row,) = expense_rows(user_id)
    assert row["amount"] == pytest.approx(123.45)
    assert row["category"] == db.CATEGORIES[0]
    assert row["date"] == "2026-03-10"
    assert row["description"] == "Team lunch"


@pytest.mark.parametrize("category", db.CATEGORIES)
def test_every_listed_category_is_accepted(user_client, user_id, category):
    resp = user_client.post(URL, data=form_data(category=category))
    assert resp.status_code in (302, 303)
    assert [r["category"] for r in expense_rows(user_id)] == [category]


@pytest.mark.parametrize(
    "amount", ["0.01", "0.5", "5", "99.9", "10000000", "10000000.00"]
)
def test_amount_within_bounds_is_accepted(user_client, user_id, amount):
    resp = user_client.post(URL, data=form_data(amount=amount))
    assert resp.status_code in (302, 303)
    (row,) = expense_rows(user_id)
    assert row["amount"] == pytest.approx(float(amount))


@pytest.mark.parametrize("day", ["2026-03-15", "2026-03-14", "2020-02-29"])
def test_today_and_past_dates_are_accepted(user_client, user_id, day):
    resp = user_client.post(URL, data=form_data(date=day))
    assert resp.status_code in (302, 303)
    assert [r["date"] for r in expense_rows(user_id)] == [day]


@pytest.mark.parametrize("description", ["", "   ", None])
def test_blank_description_is_stored_as_null(user_client, user_id, description):
    resp = user_client.post(URL, data=form_data(description=description))
    assert resp.status_code in (302, 303)
    (row,) = expense_rows(user_id)
    assert row["description"] is None


def test_blank_description_shows_as_dash(user_client):
    user_client.post(URL, data=form_data(description=""))
    row = table_row_containing(html_of(user_client, "/profile"), "2026-03-10")
    assert "—" in row
    assert "None" not in row


def test_description_is_stripped(user_client, user_id):
    user_client.post(URL, data=form_data(description="  Bus pass  "))
    assert expense_rows(user_id)[0]["description"] == "Bus pass"


@pytest.mark.parametrize("description", ["x" * 200, "  " + "x" * 200 + "  "])
def test_description_of_200_characters_is_accepted(
    user_client, user_id, description
):
    resp = user_client.post(URL, data=form_data(description=description))
    assert resp.status_code in (302, 303)
    assert expense_rows(user_id)[0]["description"] == "x" * 200


def test_sql_in_description_is_stored_literally(user_client, user_id):
    text = "x'); DELETE FROM expenses; --"
    before = len(expense_rows())
    user_client.post(URL, data=form_data(description=text))
    assert len(expense_rows()) == before + 1
    assert expense_rows(user_id)[0]["description"] == text


# ---------------------------------------------------------------- profile data


def test_new_expense_appears_in_recent_expenses(user_client):
    user_client.post(URL, data=form_data())
    row = table_row_containing(html_of(user_client, "/profile"), "Team lunch")
    assert "2026-03-10" in row
    assert db.CATEGORIES[0] in row
    assert "₹123.45" in row


@pytest.mark.parametrize(
    "amount, shown", [("50", "₹50.00"), ("99.5", "₹99.50")]
)
def test_amount_displays_with_rupee_and_two_decimals(user_client, amount, shown):
    user_client.post(URL, data=form_data(amount=amount))
    html = html_of(user_client, "/profile")
    assert shown in table_row_containing(html, "Team lunch")
    assert "$" not in html


def test_profile_totals_and_breakdown_update(client):
    login(client, DEMO_EMAIL, DEMO_PASSWORD)
    uid = db.get_user_by_email(DEMO_EMAIL)["id"]
    health_before = sum(
        r["amount"]
        for r in expense_rows(uid)
        if r["category"] == "Health"
    )

    client.post(URL, data=form_data(amount="5000", category="Health"))

    html = html_of(client, "/profile")
    stats = stat_values(html)
    assert "₹10,045.25" in stats
    assert "9" in stats
    assert "Health" in stats
    assert f"₹{health_before + 5000:,.2f}" in html
    top = db.get_category_breakdown(uid)[0]
    assert top["total"] == pytest.approx(health_before + 5000)


def test_reloading_profile_does_not_add_the_expense_again(
    user_client, user_id
):
    resp = user_client.post(URL, data=form_data(), follow_redirects=True)
    assert resp.request.path == "/profile"
    assert resp.request.method == "GET"
    html_of(user_client, "/profile")
    html_of(user_client, "/profile")
    assert len(expense_rows(user_id)) == 1


# ---------------------------------------------------------------- isolation


def test_new_expense_never_appears_on_another_users_profile(client, user_id):
    db.create_user("Other", OTHER_EMAIL, PASSWORD)
    login(client)
    client.post(URL, data=form_data(description="Secret lunch"))
    client.get("/logout")

    login(client, OTHER_EMAIL)
    html = html_of(client, "/profile")
    assert "Secret lunch" not in html
    assert "₹123.45" not in html


@pytest.mark.parametrize("where", ["form", "query"])
def test_user_id_comes_from_the_session_only(user_client, user_id, where):
    other = db.create_user("Other", OTHER_EMAIL, PASSWORD)
    if where == "form":
        user_client.post(URL, data=form_data(user_id=str(other)))
    else:
        user_client.post(f"{URL}?user_id={other}", data=form_data())
    assert len(expense_rows(user_id)) == 1
    assert expense_rows(other) == []


# ---------------------------------------------------------------- validation


@pytest.mark.parametrize(
    "amount",
    [
        None,
        "",
        "   ",
        "0",
        "0.00",
        "-5",
        "-0.01",
        "abc",
        "12abc",
        "nan",
        "NaN",
        "inf",
        "-inf",
        "Infinity",
        "1e309",
        "10000000.01",
        "10000001",
        "1.999",
        "10.005",
        "0.001",
    ],
)
def test_invalid_amount_is_rejected(user_client, amount):
    assert_rejected(user_client, form_data(amount=amount))


@pytest.mark.parametrize(
    "category", [None, "", "Groceries", db.CATEGORIES[0].lower()]
)
def test_category_outside_the_list_is_rejected(user_client, category):
    assert_rejected(user_client, form_data(category=category))


@pytest.mark.parametrize(
    "day",
    [
        None,
        "",
        "not-a-date",
        "10-03-2026",
        "2026/03/10",
        "20260310",
        "2026-3-5",
        "2026-02-30",
        "2026-13-01",
        "2026-03-10T10:00",
        "2026-03-16",
        "2027-01-01",
    ],
)
def test_missing_bad_or_future_date_is_rejected(user_client, day):
    assert_rejected(user_client, form_data(date=day))


def test_description_over_200_characters_is_rejected(user_client):
    assert_rejected(user_client, form_data(description="x" * 201))


def test_completely_empty_submission_is_rejected(user_client):
    assert_rejected(user_client, {})


@pytest.mark.parametrize(
    "field, bad",
    [
        ("amount", "-5"),
        ("amount", "abc"),
        ("amount", "1.999"),
        ("date", "2026-03-16"),
        ("description", "y" * 201),
    ],
)
def test_entered_values_stay_filled_in_after_an_error(user_client, field, bad):
    data = form_data(
        category=db.CATEGORIES[2], description='Tea "and" <snacks>'
    )
    data[field] = bad
    page = assert_rejected(user_client, data)
    for name, value in data.items():
        assert page.value(name) == value, name


def test_other_values_stay_filled_in_after_a_bad_category(user_client):
    data = form_data(category="Groceries")
    page = assert_rejected(user_client, data)
    for name in ("amount", "date", "description"):
        assert page.value(name) == data[name], name


def test_cleared_date_is_not_silently_replaced_with_today(user_client):
    page = assert_rejected(user_client, form_data(date=""))
    assert page.value("date") == ""


# ---------------------------------------------------------------- db helper


def test_create_expense_returns_new_id_and_inserts_row(user_id):
    new_id = db.create_expense(
        user_id, 42.5, db.CATEGORIES[1], "2026-03-01", "Cab"
    )
    (row,) = expense_rows(user_id)
    assert row["id"] == new_id
    assert row["amount"] == pytest.approx(42.5)
    assert row["category"] == db.CATEGORIES[1]
    assert row["date"] == "2026-03-01"
    assert row["description"] == "Cab"
    assert row["created_at"]


def test_create_expense_description_defaults_to_null(user_id):
    db.create_expense(user_id, 1.0, db.CATEGORIES[0], "2026-03-01")
    assert expense_rows(user_id)[0]["description"] is None


def test_app_routes_contain_no_sql():
    source = (ROOT / "app.py").read_text("utf-8")
    assert not re.search(
        r"\b(INSERT\s+INTO|SELECT\s.+\sFROM|DELETE\s+FROM|UPDATE\s+\w+\s+SET)\b",
        source,
    )
