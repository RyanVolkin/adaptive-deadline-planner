# AI-generated tests (ChatGPT).
from contextlib import nullcontext
from datetime import date, timedelta
from html.parser import HTMLParser
from unittest.mock import Mock

import pytest

from app import create_app
from tests.fake_auth import FakeAuthClient


TODAY = date(2026, 12, 3)


class PageLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = {}
        self.href = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            attrs = dict(attrs)
            self.href = attrs.get("href")
            if "aria-label" in attrs:
                self.links[attrs["aria-label"]] = self.href

    def handle_endtag(self, tag):
        if tag == "a":
            self.href = None

    def handle_data(self, data):
        if self.href and data.strip():
            self.links[data.strip()] = self.href


def follow(client, response, label):
    assert response.status_code == 200
    links = PageLinks()
    links.feed(response.get_data(as_text=True))
    return client.get(links.links[label])


@pytest.fixture
def page(monkeypatch):
    service = Mock()
    service.get_daily_plan.return_value = []
    service.get_weekly_plan.return_value = []
    service.get_alerts.return_value = []
    service.get_time_today.return_value = None
    service.availability_service.has_availability.return_value = True
    monkeypatch.setattr("app.get_db", lambda: None)
    monkeypatch.setattr("app.transaction", lambda connection, user_id: nullcontext())
    monkeypatch.setattr("app.build_schedule_service", lambda connection: service)
    monkeypatch.setattr("app.local_today", lambda: TODAY)
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "test",
        "SUPABASE_CLIENT": FakeAuthClient(),
    })
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = "user"
    return client, service


@pytest.mark.parametrize("path, selected_date", [
    ("/", TODAY),
    ("/?date=2026-11-24", date(2026, 11, 24)),
])
def test_switching_views_keeps_selected_day(page, path, selected_date):
    client, service = page
    weekly = follow(client, client.get(path), "Weekly")
    week_start = selected_date - timedelta(days=selected_date.weekday())
    service.get_weekly_plan.assert_called_with("user", week_start)

    daily = follow(client, weekly, "Daily")

    assert daily.status_code == 200
    service.get_daily_plan.assert_called_with("user", selected_date)


@pytest.mark.parametrize("link, days", [
    ("Previous Weekly", -7),
    ("Next Weekly", 7),
])
def test_changing_weeks_keeps_selected_weekday(page, link, days):
    client, service = page
    weekly = follow(client, client.get("/"), "Weekly")
    other_week = follow(client, weekly, link)

    daily = follow(client, other_week, "Daily")

    assert daily.status_code == 200
    service.get_daily_plan.assert_called_with("user", TODAY + timedelta(days=days))
