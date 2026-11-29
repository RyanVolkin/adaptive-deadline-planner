# AI-generated tests (Claude Opus 5.5). Prompt and response: Prompts/prompt2.txt
# Tests for the "time left today" line on the Availability, Log Work and
# Daily Plan pages. Unit tests run everywhere; page tests need
# TEST_DATABASE_URL like the other database tests.
from datetime import date, datetime, timedelta
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from app import create_app
from app.domain.availability import TimeToday
from app.repositories import TaskRepository
from app.services.schedule_service import ScheduleService
from tests.fake_auth import FakeAuthClient


TODAY = date(2026, 11, 29)  # a Sunday
TIMEZONE = "America/New_York"


# --- TimeToday ---------------------------------------------------------------

@pytest.mark.parametrize("available, used, left, over", [
    (120, 0, 120, 0),
    (120, 60, 60, 0),
    (120, 120, 0, 0),
    (120, 220, 0, 100),
    (0, 30, 0, 30),
    (0, 0, 0, 0),
])
def test_time_today_left_and_over(available, used, left, over):
    time_today = TimeToday(TODAY, available, used)

    assert (time_today.left, time_today.over) == (left, over)


# --- ScheduleService.get_time_today -------------------------------------------

def make_service(has_availability=True, week=None, used=0, work_records=True):
    availability = Mock()
    availability.has_availability.return_value = has_availability
    availability.get_week.return_value = week or [10, 20, 30, 40, 50, 60, 120]
    records = Mock()
    records.minutes_on_date.return_value = used
    return ScheduleService(
        Mock(), availability, Mock(), Mock(), clock=lambda: TODAY,
        work_records=records if work_records else None,
    ), records


def test_get_time_today_uses_todays_weekday_and_logged_minutes():
    service, records = make_service(used=45)

    assert service.get_time_today("user") == TimeToday(TODAY, 120, 45)
    records.minutes_on_date.assert_called_once_with("user", TODAY)


def test_get_time_today_accepts_an_explicit_day():
    service, records = make_service(used=5)
    monday = TODAY + timedelta(days=1)

    assert service.get_time_today("user", monday) == TimeToday(monday, 10, 5)
    records.minutes_on_date.assert_called_once_with("user", monday)


def test_get_time_today_is_none_without_saved_availability():
    service, records = make_service(has_availability=False)

    assert service.get_time_today("user") is None
    records.minutes_on_date.assert_not_called()


def test_get_time_today_without_work_records_counts_nothing_used():
    service, _ = make_service(work_records=False)

    assert service.get_time_today("user") == TimeToday(TODAY, 120, 0)


# --- Pages (PostgreSQL) -------------------------------------------------------------

def local_today():
    return datetime.now(ZoneInfo(TIMEZONE)).date()


@pytest.fixture
def client(db_connection, db_url, user_id):
    app = create_app({
        "TESTING": True, "SECRET_KEY": "test", "SUPABASE_CLIENT": FakeAuthClient(),
        "DATABASE_URL": db_url, "APP_TIMEZONE": TIMEZONE,
    })
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = user_id
    return client


PAGES = ("/availability", "/tasks/log-work", "/")


def token(client):
    client.get("/tasks/new")
    with client.session_transaction() as session:
        return session["csrf_token"]


def set_availability(client, minutes):
    data = {f"minutes_{day}": str(minutes) for day in range(7)}
    data["csrf_token"] = token(client)
    assert client.post("/availability", data=data).status_code == 302


def add_task(client, name, deadline, estimate):
    assert client.post("/tasks/new", data={
        "csrf_token": token(client), "name": name, "type": "homework",
        "priority": "medium", "deadline": deadline.isoformat(),
        "original_estimate": str(estimate),
    }).status_code == 302


def log_work(client, task_id, minutes, pct, done_when):
    return client.post(f"/tasks/{task_id}/log-work", data={
        "csrf_token": token(client), "minutes": str(minutes),
        "completion_pct": str(pct), "done_when": done_when,
    })


def line(client, path):
    response = client.get(path)
    assert response.status_code == 200
    html = response.data.decode()
    if 'class="time-today"' not in html:
        return None
    start = html.index('class="time-today"')
    return " ".join(html[start:html.index("</p>", start)].split())


def assert_line_everywhere(client, available, used, left, over=None):
    for path in PAGES:
        text = line(client, path)
        assert text is not None, path
        assert f"{available} available" in text, path
        assert f"{used} logged as done today" in text, path
        assert f"{left} left" in text, path
        if over:
            assert f"({over} over)" in text, path
        else:
            assert "over)" not in text, path


def test_no_line_before_availability_is_saved(client):
    for path in PAGES:
        assert line(client, path) is None, path


def test_line_shows_full_day_before_any_work(client):
    set_availability(client, 120)

    assert_line_everywhere(client, "2h 00m", "0h 00m", "2h 00m")
    today = local_today()
    assert f"Today ({today.strftime('%A, %b')} {today.day}):" in line(client, "/")


def test_done_today_lowers_time_left_on_all_three_pages(client, db_connection, user_id):
    set_availability(client, 120)
    add_task(client, "Report", local_today() + timedelta(days=1), 240)
    report = TaskRepository(db_connection).list_by_user(user_id)[0]

    assert log_work(client, report.id, 45, 20, "today").status_code == 302

    assert_line_everywhere(client, "2h 00m", "0h 45m", "1h 15m")


def test_done_earlier_does_not_change_time_left(client, db_connection, user_id):
    set_availability(client, 120)
    add_task(client, "Report", local_today() + timedelta(days=1), 240)
    report = TaskRepository(db_connection).list_by_user(user_id)[0]

    assert log_work(client, report.id, 45, 20, "earlier").status_code == 302

    assert_line_everywhere(client, "2h 00m", "0h 00m", "2h 00m")


def test_more_work_than_available_shows_zero_left_and_overage(client, db_connection, user_id):
    # The case from the local check: 220 minutes logged against 120 available.
    set_availability(client, 120)
    add_task(client, "Report", local_today() + timedelta(days=1), 400)
    report = TaskRepository(db_connection).list_by_user(user_id)[0]
    for minutes, pct in ((100, 25), (20, 26), (100, 50)):
        assert log_work(client, report.id, minutes, pct, "today").status_code == 302

    assert_line_everywhere(client, "2h 00m", "3h 40m", "0h 00m", over="1h 40m")


def test_saving_new_availability_updates_the_line(client, db_connection, user_id):
    set_availability(client, 120)
    add_task(client, "Report", local_today() + timedelta(days=1), 240)
    report = TaskRepository(db_connection).list_by_user(user_id)[0]
    assert log_work(client, report.id, 30, 10, "today").status_code == 302

    set_availability(client, 90)

    assert_line_everywhere(client, "1h 30m", "0h 30m", "1h 00m")
    # The weekly values themselves are unchanged by logging work.
    html = client.get("/availability").data.decode()
    assert html.count('value="90"') == 7


def test_line_matches_what_the_daily_plan_schedules_today(client, db_connection, user_id):
    set_availability(client, 120)
    today = local_today()
    add_task(client, "Report", today + timedelta(days=1), 240)
    report = TaskRepository(db_connection).list_by_user(user_id)[0]
    assert log_work(client, report.id, 50, 20, "today").status_code == 302

    planned_today = db_connection.execute(
        "SELECT COALESCE(SUM(minutes), 0) AS minutes FROM public.schedule_entries "
        "WHERE user_id = %s AND date = %s", (user_id, today),
    ).fetchone()["minutes"]

    assert "1h 10m left" in line(client, "/")
    assert planned_today == 70


def test_line_shows_on_log_work_and_availability_errors(client, db_connection, user_id):
    set_availability(client, 120)
    add_task(client, "Report", local_today() + timedelta(days=1), 240)
    report = TaskRepository(db_connection).list_by_user(user_id)[0]

    response = log_work(client, report.id, -5, 20, "today")
    assert response.status_code == 400
    assert "2h 00m left" in response.data.decode()

    data = {f"minutes_{day}": "120" for day in range(7)}
    data.update(minutes_0="abc", csrf_token=token(client))
    response = client.post("/availability", data=data)
    assert response.status_code == 400
    assert "2h 00m left" in response.data.decode()


def test_daily_plan_line_stays_on_today_when_browsing_other_days(client):
    set_availability(client, 120)
    other_day = local_today() + timedelta(days=3)

    text = line(client, f"/?view=daily&date={other_day.isoformat()}")

    today = local_today()
    assert f"Today ({today.strftime('%A, %b')} {today.day}):" in text
