# AI-generated tests (ChatGPT).
from datetime import date, datetime, timedelta, timezone

import pytest

from app import create_app
from app.domain.scheduling import ScheduleEntry
from app.domain.task import Task
from app.domain.work_record import WorkRecord
from app.repositories import (
    AvailabilityRepository,
    ScheduleRepository,
    TaskRepository,
    WorkRecordRepository,
)
from tests.fake_auth import FakeAuthClient


TODAY = date(2026, 12, 4)
YESTERDAY = TODAY - timedelta(days=1)
TOMORROW = TODAY + timedelta(days=1)
NOW = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)


@pytest.fixture
def client(db_connection, db_url, user_id, monkeypatch):
    monkeypatch.setattr("app.local_today", lambda: TODAY)
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "test",
        "SUPABASE_CLIENT": FakeAuthClient(),
        "DATABASE_URL": db_url,
    })
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = user_id
    return client


def add_task(connection, user_id, name="Report"):
    task = Task(
        user_id=user_id, name=name, type="homework", priority="medium",
        deadline=TOMORROW, original_estimate=120, starting_estimate=120,
        adjusted_estimate=120, remaining_work=120,
        created_at=NOW, updated_at=NOW,
    )
    task.id = TaskRepository(connection).insert(user_id, task)
    return task


@pytest.mark.parametrize("view", ["daily", "weekly"])
def test_new_day_replans_unfinished_work(client, db_connection, user_id, other_user_id, view):
    AvailabilityRepository(db_connection).save_week(user_id, [120] * 7)
    task = add_task(db_connection, user_id)
    other_task = add_task(db_connection, other_user_id, "Other report")
    schedules = ScheduleRepository(db_connection)
    schedules.replace_for_user(user_id, [ScheduleEntry(YESTERDAY, task.id, 120)])
    other_plan = [ScheduleEntry(YESTERDAY, other_task.id, 120)]
    schedules.replace_for_user(other_user_id, other_plan)
    WorkRecordRepository(db_connection).insert(
        user_id, WorkRecord(task.id, 45, 0, NOW - timedelta(days=1), work_date=YESTERDAY)
    )

    response = client.get(f"/?view={view}")

    assert response.status_code == 200
    assert b"Report" in response.data
    assert schedules.list_by_user(user_id) == [ScheduleEntry(TODAY, task.id, 120)]
    assert schedules.list_by_user(other_user_id) == other_plan
    assert TaskRepository(db_connection).get(user_id, task.id).remaining_work == 120


def test_browsing_another_date_still_plans_from_today(client, db_connection, user_id):
    AvailabilityRepository(db_connection).save_week(user_id, [120] * 7)
    task = add_task(db_connection, user_id)

    response = client.get(f"/?date={TOMORROW.isoformat()}")

    assert response.status_code == 200
    assert ScheduleRepository(db_connection).list_by_user(user_id) == [
        ScheduleEntry(TODAY, task.id, 120)
    ]


def test_refresh_keeps_today_logged_time_out_of_the_plan(client, db_connection, user_id):
    AvailabilityRepository(db_connection).save_week(user_id, [120] * 7)
    task = add_task(db_connection, user_id)
    WorkRecordRepository(db_connection).insert(
        user_id, WorkRecord(task.id, 45, 0, NOW, work_date=TODAY)
    )

    assert client.get("/").status_code == 200
    assert client.get("/").status_code == 200

    assert ScheduleRepository(db_connection).list_by_user(user_id) == [
        ScheduleEntry(TODAY, task.id, 75),
        ScheduleEntry(TOMORROW, task.id, 45),
    ]
    assert WorkRecordRepository(db_connection).sum_minutes(user_id, task.id) == 45


def test_no_availability_leaves_plan_empty(client, db_connection, user_id):
    add_task(db_connection, user_id)

    response = client.get("/")

    assert response.status_code == 200
    assert ScheduleRepository(db_connection).list_by_user(user_id) == []


def test_failed_refresh_keeps_previous_plan(client, db_connection, user_id, monkeypatch):
    AvailabilityRepository(db_connection).save_week(user_id, [120] * 7)
    task = add_task(db_connection, user_id)
    schedules = ScheduleRepository(db_connection)
    previous_plan = [ScheduleEntry(YESTERDAY, task.id, 120)]
    schedules.replace_for_user(user_id, previous_plan)

    def fail_after_delete(repository, owner, entries):
        repository.connection.execute(
            "DELETE FROM public.schedule_entries WHERE user_id = %s", (owner,)
        )
        raise RuntimeError("Test failure")

    monkeypatch.setattr(ScheduleRepository, "replace_for_user", fail_after_delete)

    with pytest.raises(RuntimeError, match="Test failure"):
        client.get("/")

    assert schedules.list_by_user(user_id) == previous_plan
