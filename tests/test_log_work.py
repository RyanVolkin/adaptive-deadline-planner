from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock

from app import create_app
from app.routes import tasks as task_routes
from tests.fake_auth import FakeAuthClient


USER_ID = "test-user"


def make_client(monkeypatch, service):
    monkeypatch.setattr(task_routes, "_progress_service", lambda: service)
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "test",
        "SUPABASE_CLIENT": FakeAuthClient(),
    })
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = USER_ID
    return client


def make_service():
    task = SimpleNamespace(
        id=1,
        name="Essay",
        completion_pct=25,
        remaining_work=300,
        deadline=date(2026, 12, 1),
    )
    tasks = Mock()
    tasks.list_incomplete.return_value = [task]
    # Updated by AI (Claude Opus 5.5), Prompts/prompt2.txt: the page now asks
    # the schedule service for today's time left.
    schedules = Mock()
    schedules.get_time_today.return_value = None
    return SimpleNamespace(tasks=tasks, record_work=Mock(), schedules=schedules)


def csrf_token(client):
    client.get("/tasks/log-work")
    with client.session_transaction() as session:
        return session["csrf_token"]


def test_log_work_page_shows_active_tasks_and_form(monkeypatch):
    service = make_service()
    client = make_client(monkeypatch, service)

    response = client.get("/tasks/log-work")

    assert response.status_code == 200
    assert b"Log work" in response.data
    assert b"Essay" in response.data
    assert b"<details" in response.data
    assert b"<summary>" in response.data
    assert b"<dt>Complete</dt>" in response.data
    assert b"<dt>Remain</dt>" in response.data
    assert b"<dt>Due</dt>" in response.data
    assert b'action="/tasks/1/log-work"' in response.data
    assert b'value="25"' in response.data


def test_log_work_records_minutes_and_progress(monkeypatch):
    service = make_service()
    client = make_client(monkeypatch, service)

    response = client.post(
        "/tasks/1/log-work",
        data={
            "csrf_token": csrf_token(client),
            "minutes": "45",
            "completion_pct": "50",
            "done_when": "today",
        },
    )

    assert response.status_code == 302
    assert response.headers["Location"] == "/tasks/log-work"
    # Updated by AI (Claude Opus 5.5), Prompts/prompt1.txt: done_today added.
    service.record_work.assert_called_once_with(USER_ID, 1, 45, 50, done_today=True)


def test_log_work_validation_preserves_input(monkeypatch):
    service = make_service()
    service.record_work.side_effect = ValueError({
        "completion_pct": "Completion cannot go backwards.",
    })
    client = make_client(monkeypatch, service)

    response = client.post(
        "/tasks/1/log-work",
        data={
            "csrf_token": csrf_token(client),
            "minutes": "45",
            "completion_pct": "10",
            "done_when": "today",
        },
    )

    assert response.status_code == 400
    assert b"<details class=\"form-card work-task-card\" open>" in response.data
    assert b"Completion cannot go backwards." in response.data
    assert b'value="45"' in response.data
    assert b'value="10"' in response.data


def test_log_work_rejects_non_numeric_minutes(monkeypatch):
    service = make_service()
    client = make_client(monkeypatch, service)

    response = client.post(
        "/tasks/1/log-work",
        data={
            "csrf_token": csrf_token(client),
            "minutes": "an hour",
            "completion_pct": "50",
        },
    )

    assert response.status_code == 400
    assert b"Enter a whole number of minutes" in response.data
    assert b'value="an hour"' in response.data
    service.record_work.assert_not_called()
