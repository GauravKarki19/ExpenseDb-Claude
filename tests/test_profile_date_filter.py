"""Tests for .claude/specs/06-date-filter-profile-page.md."""

import re
from datetime import date
from html import unescape
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

import app as app_module
from app import app
from database import db

EMAIL = "demo@spendly.com"
PASSWORD = "demo123"
ROOT = Path(__file__).resolve().parent.parent
PRESETS = ("All time", "This month", "Last month", "Last 3 months")


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    db.seed_db()


@pytest.fixture
def client():
    app.config["TESTING"] = True
    return app.test_client()


# ---------------------------------------------------------------- helpers


def login(client, email=EMAIL, password=PASSWORD):
    client.post("/login", data={"email": email, "password": password})
    # Consume the one-time login flash so page comparisons are stable.
    client.get("/profile")


def demo_id():
    return db.get_user_by_email(EMAIL)["id"]


def execute(sql, params=()):
    conn = db.get_db()
    try:
        conn.execute(sql, params)
        conn.commit()
    finally:
        conn.close()


def insert(user_id, day, description, amount=10.0, category="Food"):
    execute(
        "INSERT INTO expenses (user_id, amount, category, date, description) "
        "VALUES (?, ?, ?, ?, ?)",
        (user_id, amount, category, day, description),
    )


def only_expenses(*rows):
    """Replace all expenses with (date, description, amount, category) rows."""
    execute("DELETE FROM expenses")
    uid = demo_id()
    for day, description, amount, category in rows:
        insert(uid, day, description, amount, category)
    return uid


def march_data():
    return only_expenses(
        ("2026-02-28", "Before range", 1000.0, "Health"),
        ("2026-03-01", "On start", 100.0, "Food"),
        ("2026-03-15", "Middle", 300.0, "Travel"),
        ("2026-03-31", "On end", 50.0, "Food"),
        ("2026-04-01", "After range", 2000.0, "Shopping"),
    )


MARCH = "/profile?start_date=2026-03-01&end_date=2026-03-31"
ALL_MARCH_DATA = ["2026-04-01", "2026-03-31", "2026-03-15", "2026-03-01", "2026-02-28"]


def page(client, url="/profile"):
    resp = client.get(url)
    assert resp.status_code == 200
    return resp.get_data(as_text=True)


def rendered_dates(html):
    return re.findall(r"<td[^>]*>\s*(\d{4}-\d{2}-\d{2})\s*</td>", html)


def stat_values(html):
    return [
        unescape(v)
        for v in re.findall(r'profile-stat-value">\s*(.*?)\s*<', html, re.S)
    ]


def visible_words(html):
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S)
    return unescape(re.sub(r"<[^>]+>", " ", text)).split()


def links(html):
    """(link text, attributes dict) for every <a> on the page."""
    found = []
    for attrs, inner in re.findall(r"<a\b([^>]*)>(.*?)</a>", html, re.S):
        text = " ".join(unescape(re.sub(r"<[^>]+>", " ", inner)).split())
        pairs = re.findall(r'([\w-]+)(?:\s*=\s*"([^"]*)")?', attrs)
        found.append((text, {k: unescape(v) for k, v in pairs}))
    return found


def preset_link(html, label):
    matches = [attrs for text, attrs in links(html) if text == label]
    assert len(matches) == 1, f"expected exactly one '{label}' link"
    return matches[0]


def query_of(href):
    return {k: v[0] for k, v in parse_qs(urlsplit(href).query).items()}


def marking(attrs):
    """Everything about a link except where it goes."""
    result = {k: v for k, v in attrs.items() if k != "href"}
    if "class" in result:
        result["class"] = " ".join(sorted(result["class"].split()))
    return result


def input_attrs(html, name):
    for tag in re.findall(r"<input\b[^>]*>", html):
        attrs = dict(re.findall(r'([\w-]+)\s*=\s*"([^"]*)"', tag))
        if attrs.get("name") == name:
            return attrs
    raise AssertionError(f"no <input name={name!r}> on the page")


# ---------------------------------------------------------------- no filter


def test_no_parameters_shows_all_time_totals_and_rows(client):
    login(client)
    html = page(client)
    assert "₹5,045.25" in stat_values(html)
    assert "8" in stat_values(html)
    assert "Shopping" in stat_values(html)
    assert len(rendered_dates(html)) == 8


@pytest.mark.parametrize(
    "query",
    ["?start_date=&end_date=", "?start_date=", "?end_date="],
)
def test_empty_parameter_values_count_as_not_provided(client, query):
    march_data()
    login(client)
    baseline = page(client)
    html = page(client, "/profile" + query)
    assert rendered_dates(html) == ALL_MARCH_DATA
    assert stat_values(html) == stat_values(baseline)
    # No error message, so no extra visible text.
    assert visible_words(html) == visible_words(baseline)


@pytest.mark.parametrize(
    "query, expected",
    [
        ("?start_date=&end_date=2026-03-01", ["2026-03-01", "2026-02-28"]),
        ("?start_date=2026-03-31&end_date=", ["2026-04-01", "2026-03-31"]),
    ],
)
def test_one_empty_value_still_applies_the_other(client, query, expected):
    march_data()
    login(client)
    assert rendered_dates(page(client, "/profile" + query)) == expected


# ---------------------------------------------------------------- custom range


def test_custom_range_updates_total_count_and_top_category(client):
    march_data()
    login(client)
    values = stat_values(page(client, MARCH))
    assert "₹450.00" in values
    assert "3" in values
    assert "Travel" in values


def test_custom_range_table_includes_both_boundary_dates_only(client):
    march_data()
    login(client)
    html = page(client, MARCH)
    assert rendered_dates(html) == ["2026-03-31", "2026-03-15", "2026-03-01"]
    assert "On start" in html
    assert "On end" in html
    assert "Before range" not in html
    assert "After range" not in html


def test_custom_range_updates_category_breakdown_on_page(client):
    # "Travel" is older than the ten newest rows, so only the breakdown
    # (not the table) can show it. "Health" is outside the range.
    rows = [(f"2026-03-{d:02d}", f"Meal {d}", 11.0, "Food") for d in range(11, 21)]
    only_expenses(
        ("2026-03-01", "Old ticket", 7.0, "Travel"),
        ("2026-01-01", "Outside", 999.0, "Health"),
        *rows,
    )
    login(client)
    html = page(client, MARCH)
    assert "Travel" in html
    assert "₹7.00" in html
    assert "₹110.00" in html
    assert "Health" not in html


def test_range_of_a_single_day_includes_that_day(client):
    march_data()
    login(client)
    html = page(client, "/profile?start_date=2026-03-15&end_date=2026-03-15")
    assert rendered_dates(html) == ["2026-03-15"]
    assert "₹300.00" in stat_values(html)


def test_start_date_only_filters_from_that_date(client):
    march_data()
    login(client)
    html = page(client, "/profile?start_date=2026-03-15")
    assert rendered_dates(html) == ["2026-04-01", "2026-03-31", "2026-03-15"]
    assert "₹2,350.00" in stat_values(html)
    assert "3" in stat_values(html)


def test_end_date_only_filters_up_to_that_date(client):
    march_data()
    login(client)
    html = page(client, "/profile?end_date=2026-03-15")
    assert rendered_dates(html) == ["2026-03-15", "2026-03-01", "2026-02-28"]
    assert "₹1,400.00" in stat_values(html)
    assert "3" in stat_values(html)


def test_url_holds_the_filter_across_reloads_and_new_sessions(client):
    march_data()
    login(client)
    first = page(client, MARCH)
    assert page(client, MARCH) == first
    bookmarked = app.test_client()
    login(bookmarked)
    assert rendered_dates(page(bookmarked, MARCH)) == rendered_dates(first)


def test_filter_is_not_remembered_without_the_parameters(client):
    march_data()
    login(client)
    page(client, MARCH)
    assert rendered_dates(page(client)) == ALL_MARCH_DATA


# ---------------------------------------------------------------- DB helpers


def test_summary_helper_filters_inclusively():
    uid = march_data()
    summary = db.get_expense_summary(uid, "2026-03-01", "2026-03-31")
    assert summary["total"] == pytest.approx(450.0)
    assert summary["count"] == 3
    assert summary["top_category"] == "Travel"


def test_breakdown_helper_percentages_are_relative_to_filtered_total():
    uid = march_data()
    breakdown = db.get_category_breakdown(uid, "2026-03-01", "2026-03-31")
    result = {b["category"]: (b["total"], b["percent"]) for b in breakdown}
    assert result == {"Travel": (300.0, 67), "Food": (150.0, 33)}


def test_recent_helper_returns_newest_ten_within_range():
    rows = [(f"2026-03-{d:02d}", f"Day {d}", 1.0, "Food") for d in range(1, 13)]
    uid = only_expenses(("2026-04-05", "Newer but outside", 1.0, "Food"), *rows)
    recent = db.get_recent_expenses(uid, start_date="2026-03-01", end_date="2026-03-31")
    assert [r["date"] for r in recent] == [
        f"2026-03-{d:02d}" for d in range(12, 2, -1)
    ]


def test_recent_helper_honours_limit_with_range():
    uid = march_data()
    recent = db.get_recent_expenses(
        uid, limit=2, start_date="2026-03-01", end_date="2026-03-31"
    )
    assert [r["date"] for r in recent] == ["2026-03-31", "2026-03-15"]


def test_helpers_return_empty_results_for_range_without_expenses():
    uid = march_data()
    bounds = ("2020-01-01", "2020-01-31")
    assert db.get_expense_summary(uid, *bounds) == {
        "total": 0,
        "count": 0,
        "top_category": None,
    }
    assert db.get_category_breakdown(uid, *bounds) == []
    assert list(db.get_recent_expenses(uid, start_date=bounds[0], end_date=bounds[1])) == []


# ---------------------------------------------------------------- percentages


def categories(*amounts):
    return only_expenses(
        *[
            ("2026-03-10", f"Item {i}", amount, f"Cat{i}")
            for i, amount in enumerate(amounts)
        ]
    )


def test_percentages_are_never_negative_and_sum_to_100():
    # Shares are six of 16.6% and one of 0.4%. Rounding the first six and
    # giving the last one the rest would make it -2.
    uid = categories(166, 166, 166, 166, 166, 166, 4)
    percents = [
        b["percent"]
        for b in db.get_category_breakdown(uid, "2026-03-01", "2026-03-31")
    ]
    assert min(percents) >= 0
    assert sum(percents) == 100
    assert sorted(percents) == [0, 16, 16, 17, 17, 17, 17]


def test_percentages_use_largest_remainder_rounding():
    # 43.6 / 43.6 / 12.8: the two spare points go to 12.8 and one 43.6.
    uid = categories(436, 436, 128)
    breakdown = db.get_category_breakdown(uid, "2026-03-01", "2026-03-31")
    assert sorted(b["percent"] for b in breakdown) == [13, 43, 44]


def test_filtered_page_shows_no_negative_percentage(client):
    categories(166, 166, 166, 166, 166, 166, 4)
    login(client)
    html = page(client, MARCH)
    assert not re.search(r"-\d+(\.\d+)?\s*%", html)


# ---------------------------------------------------------------- presets


PRESET_CASES = {
    "year-end": (
        date(2026, 12, 27),
        {
            "All time": {},
            "This month": {"start_date": "2026-12-01", "end_date": "2026-12-31"},
            "Last month": {"start_date": "2026-11-01", "end_date": "2026-11-30"},
            "Last 3 months": {"start_date": "2026-10-01", "end_date": "2026-12-31"},
        },
    ),
    "january": (
        date(2026, 1, 15),
        {
            "All time": {},
            "This month": {"start_date": "2026-01-01", "end_date": "2026-01-31"},
            "Last month": {"start_date": "2025-12-01", "end_date": "2025-12-31"},
            "Last 3 months": {"start_date": "2025-11-01", "end_date": "2026-01-31"},
        },
    ),
    "leap-year-march-31": (
        date(2028, 3, 31),
        {
            "All time": {},
            "This month": {"start_date": "2028-03-01", "end_date": "2028-03-31"},
            "Last month": {"start_date": "2028-02-01", "end_date": "2028-02-29"},
            "Last 3 months": {"start_date": "2028-01-01", "end_date": "2028-03-31"},
        },
    ),
    "february": (
        date(2026, 2, 1),
        {
            "All time": {},
            "This month": {"start_date": "2026-02-01", "end_date": "2026-02-28"},
            "Last month": {"start_date": "2026-01-01", "end_date": "2026-01-31"},
            "Last 3 months": {"start_date": "2025-12-01", "end_date": "2026-02-28"},
        },
    ),
}


@pytest.mark.parametrize("case", PRESET_CASES)
def test_preset_links_carry_calendar_month_ranges(client, monkeypatch, case):
    today, expected = PRESET_CASES[case]
    monkeypatch.setattr(app_module, "_today", lambda: today)
    login(client)
    html = page(client)
    actual = {}
    for label in PRESETS:
        href = preset_link(html, label)["href"]
        assert urlsplit(href).path == "/profile"
        actual[label] = query_of(href)
    assert actual == expected


@pytest.mark.parametrize(
    "label, expected",
    [
        ("All time", ["2027-01-01", "2026-12-31", "2026-12-01", "2026-11-30",
                      "2026-11-01", "2026-10-01", "2026-09-30"]),
        ("This month", ["2026-12-31", "2026-12-01"]),
        ("Last month", ["2026-11-30", "2026-11-01"]),
        ("Last 3 months", ["2026-12-31", "2026-12-01", "2026-11-30",
                           "2026-11-01", "2026-10-01"]),
    ],
)
def test_following_a_preset_shows_that_range(client, monkeypatch, label, expected):
    monkeypatch.setattr(app_module, "_today", lambda: date(2026, 12, 15))
    days = ["2026-09-30", "2026-10-01", "2026-11-01", "2026-11-30",
            "2026-12-01", "2026-12-31", "2027-01-01"]
    only_expenses(*[(d, f"Spend {d}", 10.0, "Food") for d in days])
    login(client)
    href = preset_link(page(client), label)["href"]
    html = page(client, href)
    assert rendered_dates(html) == expected
    assert str(len(expected)) in stat_values(html)


@pytest.mark.parametrize("label", PRESETS)
def test_active_preset_is_marked_differently(client, monkeypatch, label):
    monkeypatch.setattr(app_module, "_today", lambda: date(2026, 12, 15))
    login(client)
    href = preset_link(page(client), label)["href"]
    html = page(client, href)
    active = marking(preset_link(html, label))
    others = [marking(preset_link(html, p)) for p in PRESETS if p != label]
    assert all(other == others[0] for other in others)
    assert active != others[0]


# ---------------------------------------------------------------- form


def test_filter_form_uses_get_on_profile_with_two_date_inputs(client):
    login(client)
    html = page(client)
    forms = re.findall(r"<form\b([^>]*)>(.*?)</form>", html, re.S)
    filter_forms = [(a, b) for a, b in forms if 'name="start_date"' in b]
    assert len(filter_forms) == 1
    attrs, body = filter_forms[0]
    method = re.search(r'method\s*=\s*"([^"]*)"', attrs)
    assert method is None or method.group(1).lower() == "get"
    action = re.search(r'action\s*=\s*"([^"]*)"', attrs)
    assert action and action.group(1) == "/profile"
    assert input_attrs(body, "start_date")["type"] == "date"
    assert input_attrs(body, "end_date")["type"] == "date"
    assert "Apply" in body


def test_form_keeps_current_values_filled_in(client):
    login(client)
    html = page(client, MARCH)
    assert input_attrs(html, "start_date")["value"] == "2026-03-01"
    assert input_attrs(html, "end_date")["value"] == "2026-03-31"


def test_clear_link_goes_to_unfiltered_profile(client):
    login(client)
    html = page(client, MARCH)
    clear = [a["href"] for text, a in links(html) if text.startswith("Clear")]
    assert clear
    assert all(href == "/profile" for href in clear)


def test_filter_bar_sits_between_account_header_and_stat_tiles(client):
    login(client)
    html = page(client)
    assert (
        html.index("Member since")
        < html.index('name="start_date"')
        < html.index("profile-stat-value")
    )


# ---------------------------------------------------------------- empty states


def test_range_without_expenses_shows_zero_totals_and_no_rows(client):
    march_data()
    login(client)
    html = page(client, "/profile?start_date=2020-01-01&end_date=2020-01-31")
    assert "₹0.00" in stat_values(html)
    assert "0" in stat_values(html)
    assert rendered_dates(html) == []
    assert "$" not in html


def test_range_without_expenses_has_its_own_empty_state(client):
    march_data()
    login(client)
    html = page(client, "/profile?start_date=2020-01-01&end_date=2020-01-31")
    assert "no expenses" in " ".join(visible_words(html)).lower()
    assert "No expenses yet" not in html


def test_range_without_expenses_offers_a_way_to_clear(client):
    march_data()
    login(client)
    html = page(client, "/profile?start_date=2020-01-01&end_date=2020-01-31")
    assert any(a.get("href") == "/profile" and "Clear" in t for t, a in links(html))


def test_new_user_without_expenses_sees_no_expenses_yet(client):
    db.create_user("New Person", "new@example.com", "password123")
    login(client, "new@example.com", "password123")
    assert "No expenses yet" in page(client)


# ---------------------------------------------------------------- invalid input


INVALID_QUERIES = [
    "start_date=abc",
    "end_date=abc",
    "start_date=2026-13-01",
    "start_date=2026-02-30",
    "start_date=01-03-2026",
    "start_date=2026/03/01",
    "start_date=2026-3-1",
    "start_date=20260301",
    "start_date=2026-W10-1",
    "start_date=2026-03-01T00:00:00",
    "start_date=abc&end_date=2026-03-31",
    "start_date=2026-03-01&end_date=abc",
    "start_date=2026-03-31&end_date=2026-03-01",
    "start_date=%27+OR+1%3D1+--",
]


@pytest.mark.parametrize("query", INVALID_QUERIES)
def test_invalid_input_shows_message_and_unfiltered_data(client, query):
    march_data()
    login(client)
    baseline = page(client)
    html = page(client, "/profile?" + query)
    assert rendered_dates(html) == ALL_MARCH_DATA
    assert stat_values(html) == stat_values(baseline)
    # A message was added: visible text that the unfiltered page lacks.
    extra = set(visible_words(html)) - set(visible_words(baseline))
    assert extra, "expected an error message on the page"
    assert "$" not in html


def test_sql_in_date_parameter_leaves_data_intact(client):
    uid = march_data()
    login(client)
    page(client, "/profile?start_date=2026-01-01%27%3B+DROP+TABLE+expenses%3B+--")
    assert db.get_expense_summary(uid)["count"] == 5


# ---------------------------------------------------------------- access


@pytest.mark.parametrize(
    "query",
    ["start_date=2026-01-01", "end_date=2026-01-01", "start_date=abc"],
)
def test_logged_out_filtered_profile_redirects_to_login(client, query):
    resp = client.get("/profile?" + query)
    assert resp.status_code == 302
    assert urlsplit(resp.headers["Location"]).path == "/login"


@pytest.mark.parametrize(
    "query",
    [
        "",
        "?start_date=2026-03-01&end_date=2026-03-31",
        "?start_date=2026-03-01",
        "?end_date=2026-03-31",
        "?start_date=abc",
        "?start_date=2026-03-31&end_date=2026-03-01",
        "?start_date=2026-03-01&user_id={other}",
    ],
)
def test_user_never_sees_another_users_expenses(client, query):
    march_data()
    other = db.create_user("Other", "other@example.com", "password123")
    insert(other, "2026-03-10", "Secret purchase", 7777.0, "Secretcat")
    login(client)
    html = page(client, "/profile" + query.format(other=other))
    assert "Secret purchase" not in html
    assert "Secretcat" not in html
    assert "7,777" not in html


def test_helpers_with_range_stay_scoped_to_the_user():
    uid = march_data()
    other = db.create_user("Other", "other@example.com", "password123")
    insert(other, "2026-03-10", "Secret purchase", 7777.0, "Secretcat")
    bounds = {"start_date": "2026-03-01", "end_date": "2026-03-31"}
    assert db.get_expense_summary(uid, **bounds)["count"] == 3
    assert "Secretcat" not in {
        b["category"] for b in db.get_category_breakdown(uid, **bounds)
    }
    assert "Secret purchase" not in {
        r["description"] for r in db.get_recent_expenses(uid, **bounds)
    }


# ---------------------------------------------------------------- rules


def test_filtered_page_uses_rupee_not_dollar(client):
    march_data()
    login(client)
    html = page(client, MARCH)
    assert "₹450.00" in html
    assert "$" not in html


def test_profile_css_has_no_hardcoded_hex_colours():
    css = (ROOT / "static" / "css" / "profile.css").read_text(encoding="utf-8")
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    assert re.findall(r":[^;{}]*#[0-9a-fA-F]{3,8}\b", css) == []
