"""Spec tests for .claude/specs/06-date-filter-profile-page.md."""

import re
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

import app as app_module
from app import app
from database import db

DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"
EMAIL = "filter@example.com"
OTHER_EMAIL = "other@example.com"
PASSWORD = "password123"

PRESETS = ("All time", "This month", "Last month", "Last 3 months")
TODAY = date(2026, 3, 15)

# (amount, category, date, description)
EXPENSES = [
    (9000.00, "Shopping", "2025-12-31", "dec-shopping"),
    (100.00, "Food", "2026-01-01", "jan-first"),
    (200.00, "Transport", "2026-01-31", "jan-last"),
    (300.00, "Bills", "2026-02-01", "feb-first"),
    (50.00, "Food", "2026-02-28", "feb-last"),
    (25.00, "Food", "2026-03-01", "mar-first"),
    (75.00, "Transport", "2026-03-31", "mar-last"),
    (4000.00, "Shopping", "2026-04-01", "apr-first"),
]
ALL = {e[3] for e in EXPENSES}


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    db.seed_db()


@pytest.fixture
def client():
    app.config["TESTING"] = True
    return app.test_client()


def insert(user_id, amount, category, day, description):
    conn = db.get_db()
    try:
        conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, amount, category, day, description),
        )
        conn.commit()
    finally:
        conn.close()


def login(client, email=EMAIL, password=PASSWORD):
    client.post("/login", data={"email": email, "password": password})
    # Consume the one-off post-login message so page comparisons are stable.
    client.get("/profile")


@pytest.fixture
def user_id():
    uid = db.create_user("Filter Person", EMAIL, PASSWORD)
    for expense in EXPENSES:
        insert(uid, *expense)
    return uid


@pytest.fixture
def user_client(client, user_id):
    login(client)
    return client


@pytest.fixture
def frozen_today(monkeypatch):
    def freeze(day):
        monkeypatch.setattr(app_module, "_today", lambda: day)

    freeze(TODAY)
    return freeze


class Page(HTMLParser):
    """Collects links, inputs, forms, buttons and visible text chunks."""

    def __init__(self, html):
        super().__init__()
        self.links, self.inputs, self.forms = [], [], []
        self.buttons, self.chunks = [], []
        self._link = None
        self._hidden = 0
        self._in_button = False
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style"):
            self._hidden += 1
        elif tag == "a":
            self._link = {"attrs": attrs, "text": ""}
            self.links.append(self._link)
        elif tag == "input":
            self.inputs.append(attrs)
            if attrs.get("type") == "submit":
                self.buttons.append(attrs.get("value", ""))
        elif tag == "form":
            self.forms.append(attrs)
        elif tag == "button":
            self._in_button = True

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._hidden -= 1
        elif tag == "a":
            self._link = None
        elif tag == "button":
            self._in_button = False

    def handle_data(self, data):
        text = " ".join(data.split())
        if not text or self._hidden:
            return
        self.chunks.append(text)
        if self._link is not None:
            self._link["text"] = f"{self._link['text']} {text}".strip()
        if self._in_button:
            self.buttons.append(text)

    def link(self, text):
        found = [a for a in self.links if a["text"] == text]
        assert len(found) == 1, f"expected exactly one {text!r} link"
        return found[0]["attrs"]

    def date_input(self, name):
        found = [
            i for i in self.inputs
            if i.get("name") == name and i.get("type") == "date"
        ]
        assert len(found) == 1, f"expected one date input named {name!r}"
        return found[0]


def get_html(client, **params):
    url = "/profile" + (f"?{urlencode(params)}" if params else "")
    resp = client.get(url)
    assert resp.status_code == 200
    return resp.get_data(as_text=True)


def rows(html):
    """Descriptions from EXPENSES that appear in the page."""
    return {d for d in ALL if d in html}


def has_count(html, n):
    """A tile shows the number on its own, or as 'n expense(s)'."""
    return re.search(rf">\s*{n}(\s+expenses?)?\s*<", html) is not None


def added_sentences(html, baseline_html):
    """Visible multi-word text in html that the baseline page lacks."""
    old = set(Page(baseline_html).chunks)
    return [
        c for c in Page(html).chunks
        if c not in old and len(re.findall(r"[A-Za-z]{2,}", c)) >= 3
    ]


def query_of(href):
    parts = urlsplit(href)
    assert parts.path == "/profile"
    return {k: v[0] for k, v in parse_qs(parts.query).items()}


def marker(attrs):
    return {k: v for k, v in attrs.items() if k != "href"}


def assert_only_active(html, active):
    page = Page(html)
    markers = {name: marker(page.link(name)) for name in PRESETS}
    inactive = [markers[name] for name in PRESETS if name != active]
    assert all(m == inactive[0] for m in inactive), markers
    assert markers[active] != inactive[0], markers


def snapshot():
    conn = db.get_db()
    try:
        return tuple(
            [tuple(r) for r in conn.execute(sql).fetchall()]
            for sql in (
                "SELECT * FROM users ORDER BY id",
                "SELECT * FROM expenses ORDER BY id",
                "SELECT type, name, sql FROM sqlite_master ORDER BY name",
            )
        )
    finally:
        conn.close()


# ---------------------------------------------------------------- auth

@pytest.mark.parametrize(
    "query",
    [
        "start_date=2026-01-01",
        "end_date=2026-01-31",
        "start_date=2026-01-01&end_date=2026-01-31",
        "start_date=abc",
    ],
)
def test_logged_out_filtered_profile_redirects_to_login(client, query):
    resp = client.get(f"/profile?{query}")
    assert resp.status_code == 302
    assert urlsplit(resp.headers["Location"]).path == "/login"


# ---------------------------------------------------------------- no filter

def test_no_parameters_shows_all_time_data(client):
    login(client, DEMO_EMAIL, DEMO_PASSWORD)
    html = get_html(client)
    assert "₹5,045.25" in html
    assert has_count(html, 8)
    assert "Shopping" in html
    assert "Electricity bill" in html
    assert len(re.findall(r"<td[^>]*>\s*\d{4}-\d{2}-\d{2}\s*</td>", html)) == 8


def test_no_parameters_includes_every_expense(user_client):
    html = get_html(user_client)
    assert rows(html) == ALL
    assert "₹13,750.00" in html


@pytest.mark.parametrize(
    "params",
    [
        {"start_date": "", "end_date": ""},
        {"start_date": ""},
        {"end_date": ""},
    ],
)
def test_empty_parameters_count_as_not_provided(user_client, params):
    baseline = get_html(user_client)
    html = get_html(user_client, **params)
    assert rows(html) == ALL
    assert Page(html).chunks == Page(baseline).chunks


def test_empty_start_with_end_date_filters_by_end_only(user_client):
    baseline = get_html(user_client)
    html = get_html(user_client, start_date="", end_date="2026-01-01")
    assert rows(html) == {"dec-shopping", "jan-first"}
    assert not added_sentences(html, baseline)


# ---------------------------------------------------------------- filtering

def test_custom_range_updates_total_count_breakdown_and_table(user_client):
    html = get_html(user_client, start_date="2026-01-01", end_date="2026-02-28")
    assert rows(html) == {"jan-first", "jan-last", "feb-first", "feb-last"}
    assert "₹650.00" in html  # total
    assert has_count(html, 4)
    for category_total in ("₹300.00", "₹200.00", "₹150.00"):
        assert category_total in html
    assert "Bills" in html  # top category in range
    assert "Shopping" not in html  # all-time top category is out of range
    assert "₹13,750.00" not in html


def test_both_boundary_dates_are_included(user_client):
    html = get_html(user_client, start_date="2026-01-31", end_date="2026-02-01")
    assert rows(html) == {"jan-last", "feb-first"}
    assert "₹500.00" in html


def test_same_start_and_end_date_is_a_valid_one_day_range(user_client):
    baseline = get_html(user_client)
    html = get_html(user_client, start_date="2026-02-01", end_date="2026-02-01")
    assert rows(html) == {"feb-first"}
    assert has_count(html, 1)
    assert not added_sentences(html, baseline)


def test_start_date_alone_filters_from_that_date(user_client):
    html = get_html(user_client, start_date="2026-03-01")
    assert rows(html) == {"mar-first", "mar-last", "apr-first"}
    assert "₹4,100.00" in html
    assert has_count(html, 3)


def test_end_date_alone_filters_up_to_that_date(user_client):
    html = get_html(user_client, end_date="2026-01-31")
    assert rows(html) == {"dec-shopping", "jan-first", "jan-last"}
    assert "₹9,300.00" in html
    assert has_count(html, 3)


def test_filtered_page_uses_rupee_not_dollar(user_client):
    html = get_html(user_client, start_date="2026-01-01", end_date="2026-02-28")
    assert "₹" in html
    assert "$" not in html


def test_filter_is_held_in_url_so_a_fresh_session_shows_same_data(user_client):
    url = "/profile?start_date=2026-02-01&end_date=2026-02-28"
    first = user_client.get(url).get_data(as_text=True)
    other_browser = app.test_client()
    login(other_browser)
    second = other_browser.get(url).get_data(as_text=True)
    assert rows(first) == rows(second) == {"feb-first", "feb-last"}


def test_filter_does_not_persist_to_a_url_without_parameters(user_client):
    get_html(user_client, start_date="2026-02-01", end_date="2026-02-28")
    assert rows(get_html(user_client)) == ALL


# ---------------------------------------------------------------- filter bar

def test_form_is_get_to_profile_with_date_inputs_and_apply(user_client):
    page = Page(get_html(user_client))
    forms = [
        f for f in page.forms
        if urlsplit(f.get("action", "")).path == "/profile"
    ]
    assert len(forms) == 1
    assert forms[0].get("method", "get").lower() == "get"
    page.date_input("start_date")
    page.date_input("end_date")
    assert "Apply" in page.buttons


def test_form_keeps_current_values_filled_in(user_client):
    page = Page(
        get_html(user_client, start_date="2026-01-01", end_date="2026-02-28")
    )
    assert page.date_input("start_date").get("value") == "2026-01-01"
    assert page.date_input("end_date").get("value") == "2026-02-28"


def test_clear_link_points_to_unfiltered_profile(user_client):
    page = Page(get_html(user_client, start_date="2026-01-01"))
    assert query_of(page.link("Clear")["href"]) == {}


# ---------------------------------------------------------------- presets

@pytest.mark.parametrize(
    "today, preset, start, end",
    [
        (date(2026, 3, 15), "This month", "2026-03-01", "2026-03-31"),
        (date(2026, 3, 15), "Last month", "2026-02-01", "2026-02-28"),
        (date(2026, 3, 15), "Last 3 months", "2026-01-01", "2026-03-31"),
        (date(2026, 1, 10), "This month", "2026-01-01", "2026-01-31"),
        (date(2026, 1, 10), "Last month", "2025-12-01", "2025-12-31"),
        (date(2026, 1, 10), "Last 3 months", "2025-11-01", "2026-01-31"),
        (date(2026, 2, 1), "Last 3 months", "2025-12-01", "2026-02-28"),
        (date(2028, 3, 31), "Last month", "2028-02-01", "2028-02-29"),
        (date(2026, 12, 31), "This month", "2026-12-01", "2026-12-31"),
    ],
)
def test_preset_link_has_calendar_month_range(
    user_client, frozen_today, today, preset, start, end
):
    frozen_today(today)
    page = Page(get_html(user_client))
    assert query_of(page.link(preset)["href"]) == {
        "start_date": start,
        "end_date": end,
    }


def test_all_time_preset_link_has_no_dates(user_client, frozen_today):
    page = Page(get_html(user_client, start_date="2026-01-01"))
    assert query_of(page.link("All time")["href"]) == {}


@pytest.mark.parametrize(
    "preset, expected",
    [
        ("All time", ALL),
        ("This month", {"mar-first", "mar-last"}),
        ("Last month", {"feb-first", "feb-last"}),
        (
            "Last 3 months",
            {"jan-first", "jan-last", "feb-first", "feb-last",
             "mar-first", "mar-last"},
        ),
    ],
)
def test_following_preset_shows_its_range_and_marks_it_active(
    user_client, frozen_today, preset, expected
):
    href = Page(get_html(user_client)).link(preset)["href"]
    resp = user_client.get(href)
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert rows(html) == expected
    assert_only_active(html, preset)


def test_all_time_is_marked_active_without_parameters(
    user_client, frozen_today
):
    assert_only_active(get_html(user_client), "All time")


# ---------------------------------------------------------------- empty states

def test_range_without_expenses_shows_zero_total_and_count(user_client):
    html = get_html(user_client, start_date="2020-01-01", end_date="2020-01-31")
    assert "₹0.00" in html
    assert has_count(html, 0)
    assert rows(html) == set()


def test_range_without_expenses_has_its_own_empty_state(user_client):
    baseline = get_html(user_client)
    html = get_html(user_client, start_date="2020-01-01", end_date="2020-01-31")
    assert "No expenses yet" not in html
    assert added_sentences(html, baseline), "no filtered empty-state message"
    assert query_of(Page(html).link("Clear")["href"]) == {}


def test_new_user_without_expenses_sees_no_expenses_yet(client):
    db.create_user("New Person", OTHER_EMAIL, PASSWORD)
    login(client, OTHER_EMAIL)
    assert "No expenses yet" in get_html(client)


# ---------------------------------------------------------------- invalid input

@pytest.mark.parametrize("field", ["start_date", "end_date"])
@pytest.mark.parametrize(
    "value",
    [
        "abc",
        "2026-13-01",
        "2026-02-30",
        "01/02/2026",
        "2026-2-1",
        "20260201",
        "2026-W06-1",
        "2026-02-01T00:00:00",
        "2026-02-01' OR '1'='1",
    ],
)
def test_unparseable_date_shows_message_and_unfiltered_data(
    user_client, field, value
):
    baseline = get_html(user_client)
    html = get_html(user_client, **{field: value})
    assert rows(html) == ALL
    assert "₹13,750.00" in html
    assert added_sentences(html, baseline), "no error message shown"


@pytest.mark.parametrize(
    "params",
    [
        {"start_date": "abc", "end_date": "2026-01-31"},
        {"start_date": "2026-03-01", "end_date": "abc"},
    ],
)
def test_one_bad_date_leaves_the_data_unfiltered(user_client, params):
    baseline = get_html(user_client)
    html = get_html(user_client, **params)
    assert rows(html) == ALL
    assert added_sentences(html, baseline), "no error message shown"


def test_reversed_range_shows_message_and_unfiltered_data(user_client):
    baseline = get_html(user_client)
    html = get_html(user_client, start_date="2026-03-01", end_date="2026-02-01")
    assert rows(html) == ALL
    assert "₹13,750.00" in html
    assert added_sentences(html, baseline), "no error message shown"


def test_script_in_date_parameter_is_not_reflected_unescaped(user_client):
    payload = '"><script>alert(1)</script>'
    html = get_html(user_client, start_date=payload)
    assert payload not in html


# ---------------------------------------------------------------- isolation

@pytest.mark.parametrize(
    "params",
    [
        {},
        {"start_date": "2026-02-01", "end_date": "2026-02-28"},
        {"start_date": "2026-02-01"},
        {"end_date": "2026-02-28"},
        {"start_date": "abc"},
        {"start_date": "2026-03-01", "end_date": "2026-02-01"},
    ],
)
def test_user_never_sees_another_users_expenses(user_client, params):
    other = db.create_user("Other", OTHER_EMAIL, PASSWORD)
    insert(other, 7777.77, "Health", "2026-02-15", "other-secret")
    html = get_html(user_client, **params, user_id=other)
    assert "other-secret" not in html
    assert "7,777.77" not in html
    assert "Health" not in html


# ---------------------------------------------------------------- side effects

@pytest.mark.parametrize(
    "params",
    [
        {"start_date": "2026-01-01", "end_date": "2026-02-28"},
        {"start_date": "2020-01-01", "end_date": "2020-01-31"},
        {"start_date": "abc"},
        {"end_date": "'; DROP TABLE expenses; --"},
    ],
)
def test_filtering_does_not_change_the_database(user_client, params):
    before = snapshot()
    get_html(user_client, **params)
    assert snapshot() == before


# ---------------------------------------------------------------- db helpers

def test_summary_respects_inclusive_range(user_id):
    summary = db.get_expense_summary(
        user_id, start_date="2026-01-01", end_date="2026-02-01"
    )
    assert summary["count"] == 3
    assert summary["total"] == pytest.approx(600.0)
    assert summary["top_category"] == "Bills"


def test_summary_with_only_start_or_only_end(user_id):
    assert db.get_expense_summary(user_id, start_date="2026-03-31")["count"] == 2
    assert db.get_expense_summary(user_id, end_date="2026-01-01")["count"] == 2


def test_helpers_return_empty_results_for_empty_range(user_id):
    window = {"start_date": "2020-01-01", "end_date": "2020-01-31"}
    summary = db.get_expense_summary(user_id, **window)
    assert summary["count"] == 0
    assert summary["total"] == 0
    assert summary["top_category"] is None
    assert db.get_category_breakdown(user_id, **window) == []
    assert list(db.get_recent_expenses(user_id, **window)) == []


def test_breakdown_percentages_are_relative_to_filtered_total(user_id):
    breakdown = db.get_category_breakdown(
        user_id, start_date="2026-03-01", end_date="2026-03-31"
    )
    assert {b["category"]: b["percent"] for b in breakdown} == {
        "Transport": 75,
        "Food": 25,
    }


def test_breakdown_uses_largest_remainder_rounding():
    uid = db.create_user("Round", "round@example.com", PASSWORD)
    amounts = {"A": 40.45, "B": 30.44, "C": 15.43, "D": 13.42, "E": 0.26}
    for category, amount in amounts.items():
        insert(uid, amount, category, "2026-02-10", category)
    insert(uid, 500.0, "Outside", "2025-02-10", "outside")
    breakdown = db.get_category_breakdown(uid, start_date="2026-01-01")
    assert {b["category"]: b["percent"] for b in breakdown} == {
        "A": 41,
        "B": 31,
        "C": 15,
        "D": 13,
        "E": 0,
    }


@pytest.mark.parametrize("categories", [3, 7, 150, 201])
def test_breakdown_is_never_negative_and_sums_to_100(categories):
    uid = db.create_user("Many", "many@example.com", PASSWORD)
    for i in range(categories):
        insert(uid, 10.0, f"cat{i}", "2026-02-10", "x")
    breakdown = db.get_category_breakdown(
        uid, start_date="2026-02-01", end_date="2026-02-28"
    )
    percents = [b["percent"] for b in breakdown]
    assert sum(percents) == 100
    assert min(percents) >= 0
    assert max(percents) - min(percents) <= 1


def test_recent_expenses_returns_newest_ten_within_range():
    uid = db.create_user("Ten", "ten@example.com", PASSWORD)
    for day in range(1, 16):
        insert(uid, 1.0, "Food", f"2026-02-{day:02d}", f"d{day}")
    insert(uid, 1.0, "Food", "2026-03-05", "newer-outside")
    result = db.get_recent_expenses(
        uid, start_date="2026-02-01", end_date="2026-02-14"
    )
    assert [r["date"] for r in result] == [
        f"2026-02-{day:02d}" for day in range(14, 4, -1)
    ]


def test_recent_expenses_honours_limit_with_range(user_id):
    result = db.get_recent_expenses(
        user_id, limit=2, start_date="2026-01-01", end_date="2026-02-28"
    )
    assert [r["description"] for r in result] == ["feb-last", "feb-first"]


@pytest.mark.parametrize(
    "helper",
    [db.get_expense_summary, db.get_category_breakdown, db.get_recent_expenses],
)
def test_helpers_keep_the_user_restriction_when_filtering(user_id, helper):
    window = {"start_date": "2026-02-01", "end_date": "2026-02-28"}
    before = [dict(r) for r in helper(user_id, **window)] if (
        helper is not db.get_expense_summary
    ) else helper(user_id, **window)
    other = db.create_user("Other", OTHER_EMAIL, PASSWORD)
    insert(other, 7777.77, "Health", "2026-02-15", "other-secret")
    after = [dict(r) for r in helper(user_id, **window)] if (
        helper is not db.get_expense_summary
    ) else helper(user_id, **window)
    assert after == before


# ---------------------------------------------------------------- style rule

def test_profile_css_uses_no_hardcoded_hex_colours():
    css = Path(app.static_folder, "css", "profile.css").read_text("utf-8")
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    assert re.findall(r":[^;{}]*(#[0-9a-fA-F]{3,8})\b", css) == []
