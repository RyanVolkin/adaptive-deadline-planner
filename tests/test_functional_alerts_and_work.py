# AI-generated tests (Claude Opus 5.5). Prompt and response: Prompts/prompt1.txt
# End-to-end tests that follow the functional test cases through the web
# pages with a real PostgreSQL database (skipped unless TEST_DATABASE_URL is
# set, like the other database tests). Covers deadline alerts (TC-3.02,
# TC-5.01, TC-5.03, TC-5.05) and work logged as done today or earlier
# (W-01, W-02, W-03).
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app import create_app
from app.domain.task import Task
from app.domain.work_record import WorkRecord
from app.repositories import TaskRepository, WorkRecordRepository
from tests.fake_auth import FakeAuthClient


TIMEZONE = "America/New_York"


def local_today():
    return datetime.now(ZoneInfo(TIMEZONE)).date()


@pytest.fixture
def today():
    return local_today()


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


def token(client):
    client.get("/tasks/new")
    with client.session_transaction() as session:
        return session["csrf_token"]


def set_availability(client, week):
    data = {f"minutes_{day}": str(minutes) for day, minutes in enumerate(week)}
    data["csrf_token"] = token(client)
    assert client.post("/availability", data=data).status_code == 302


def add_task(client, name, deadline, estimate, priority="medium"):
    response = client.post("/tasks/new", data={
        "csrf_token": token(client), "name": name, "type": "homework",
        "priority": priority, "deadline": deadline.isoformat(),
        "original_estimate": str(estimate),
    })
    assert response.status_code == 302, response.data


def edit_task(client, task, **changes):
    data = {
        "csrf_token": token(client), "name": task.name, "type": task.type,
        "priority": task.priority, "deadline": task.deadline.isoformat(),
        "original_estimate": str(task.original_estimate),
    }
    data.update({key: str(value) for key, value in changes.items()})
    return client.post(f"/tasks/{task.id}/edit", data=data)


def log_work(client, task_id, minutes, pct, done_when="today"):
    data = {"csrf_token": token(client), "minutes": str(minutes),
            "completion_pct": str(pct)}
    if done_when is not None:
        data["done_when"] = done_when
    return client.post(f"/tasks/{task_id}/log-work", data=data)


def task_named(db_connection, user_id, name):
    return next(task for task in TaskRepository(db_connection).list_by_user(user_id)
                if task.name == name)


def schedule(db_connection, user_id):
    return db_connection.execute(
        """SELECT s.date, t.name, s.minutes FROM public.schedule_entries s
           JOIN public.tasks t ON t.id = s.task_id
           WHERE s.user_id = %s ORDER BY s.date, s.id""",
        (user_id,),
    ).fetchall()


def total_for(entries, name):
    return sum(row["minutes"] for row in entries if row["name"] == name)


def per_day(entries):
    totals = {}
    for row in entries:
        totals[row["date"]] = totals.get(row["date"], 0) + row["minutes"]
    return totals


def page(client, path):
    response = client.get(path)
    assert response.status_code == 200
    return response.data.decode()


# --- Deadline alerts ------------------------------------------------------------

def test_tc_3_02_task_due_today_shows_risk_alert(client, today):
    set_availability(client, [120] * 7)
    add_task(client, "A" * 100, today, 1, priority="high")

    html = page(client, "/tasks")

    assert "Needs attention" in html
    assert f"{'A' * 100} is at risk" in html


def test_tc_5_01_a_and_b_at_risk_and_schedule_fits(client, db_connection, user_id, today):
    set_availability(client, [120] * 7)
    add_task(client, "Assignment A", today + timedelta(days=5), 240)
    add_task(client, "Assignment B", today + timedelta(days=5), 240)
    add_task(client, "Assignment C", today + timedelta(days=10), 120)

    for path in ("/tasks", "/"):
        html = page(client, path)
        assert "Assignment A is at risk" in html
        assert "Assignment B is at risk" in html
        assert "Assignment C is at risk" not in html
        assert "leaving only 4h 00m to spare" in html

    entries = schedule(db_connection, user_id)
    assert total_for(entries, "Assignment A") == 240
    assert total_for(entries, "Assignment B") == 240
    assert total_for(entries, "Assignment C") == 120
    deadlines = {"Assignment A": 5, "Assignment B": 5, "Assignment C": 10}
    for row in entries:
        assert row["date"] <= today + timedelta(days=deadlines[row["name"]])
    assert max(per_day(entries).values()) <= 120


def test_tc_5_03_risk_flag_follows_the_300_minute_boundary(
        client, db_connection, user_id, today):
    tomorrow = today + timedelta(days=1)
    week = [0] * 7
    week[tomorrow.weekday()] = 800
    set_availability(client, week)

    add_task(client, "Edge task", tomorrow, 500)
    assert "Edge task is at risk" in page(client, "/tasks")

    edge = task_named(db_connection, user_id, "Edge task")
    assert edit_task(client, edge, original_estimate=499).status_code == 302
    assert "Edge task is at risk" not in page(client, "/tasks")

    edge = task_named(db_connection, user_id, "Edge task")
    assert edit_task(client, edge, original_estimate=501).status_code == 302
    html = page(client, "/tasks")
    assert "Edge task is at risk" in html
    assert "leaving only 4h 59m to spare" in html


def test_tc_5_05_missed_deadline_alert_and_reschedule(
        client, db_connection, user_id, today):
    set_availability(client, [120] * 7)
    yesterday = today - timedelta(days=1)
    now = datetime.now(ZoneInfo(TIMEZONE))
    task = Task(
        user_id=user_id, name="Task 1", type="homework", priority="medium",
        deadline=yesterday, original_estimate=180, starting_estimate=180,
        adjusted_estimate=180, remaining_work=180,
        created_at=now - timedelta(days=2), updated_at=now - timedelta(days=2),
    )
    task.id = TaskRepository(db_connection).insert(user_id, task)

    # Step 1: the task is overdue, with a notice and a way to reschedule.
    html = page(client, "/tasks")
    assert "<td>Overdue</td>" in html
    assert "Task 1 was due" in html and "is not finished" in html
    assert f'href="/tasks/{task.id}/edit">Reschedule</a>' in html
    assert "Task 1 was due" in page(client, "/")

    # Step 2: reschedule to tomorrow.
    tomorrow = today + timedelta(days=1)
    assert edit_task(client, task, deadline=tomorrow.isoformat()).status_code == 302
    html = page(client, "/tasks")
    assert "<td>Overdue</td>" not in html
    assert "Task 1 was due" not in html

    # Step 3: 180 minutes through the new deadline, at most 120 a day.
    entries = schedule(db_connection, user_id)
    assert total_for(entries, "Task 1") == 180
    assert all(row["date"] in (today, tomorrow) for row in entries)
    assert max(per_day(entries).values()) <= 120


def test_no_alerts_when_there_is_enough_time(client, today):
    set_availability(client, [120] * 7)
    add_task(client, "Essay draft", today + timedelta(days=14), 90)  # TC-3.01

    assert "Needs attention" not in page(client, "/tasks")
    assert "Needs attention" not in page(client, "/")


def test_tc_3_13_no_risk_alert_before_availability_is_saved(client, today):
    # TC-3.13: before availability is saved, no at-risk alert can be worked out.
    add_task(client, "First task", today, 60)
    assert "is at risk" not in page(client, "/tasks")


# --- Work logged as done today or earlier --------------------------------------

def test_ryans_example_done_today_uses_todays_time(client, db_connection, user_id, today):
    set_availability(client, [120] * 7)
    tomorrow = today + timedelta(days=1)
    add_task(client, "Report", tomorrow, 240)
    entries = schedule(db_connection, user_id)
    assert per_day(entries) == {today: 120, tomorrow: 120}

    report = task_named(db_connection, user_id, "Report")
    assert log_work(client, report.id, 60, 25, "today").status_code == 302

    # 180 minutes are left. Only 60 of today's 120 minutes are still free.
    entries = schedule(db_connection, user_id)
    assert per_day(entries) == {today: 60, tomorrow: 120}
    records = WorkRecordRepository(db_connection).list_for_task(user_id, report.id)
    assert [record.work_date for record in records] == [today]


def test_done_earlier_leaves_todays_time_free(client, db_connection, user_id, today):
    set_availability(client, [120] * 7)
    tomorrow = today + timedelta(days=1)
    add_task(client, "Report", tomorrow, 240)
    report = task_named(db_connection, user_id, "Report")

    assert log_work(client, report.id, 60, 25, "earlier").status_code == 302

    entries = schedule(db_connection, user_id)
    assert per_day(entries) == {today: 120, tomorrow: 60}
    records = WorkRecordRepository(db_connection).list_for_task(user_id, report.id)
    assert [record.work_date for record in records] == [None]


def test_work_done_today_on_one_task_frees_less_time_for_others(
        client, db_connection, user_id, today):
    set_availability(client, [120] * 7)
    tomorrow = today + timedelta(days=1)
    add_task(client, "Reading", tomorrow, 120)
    add_task(client, "Essay", tomorrow, 120)
    reading = task_named(db_connection, user_id, "Reading")

    assert log_work(client, reading.id, 100, 100, "today").status_code == 302

    # Reading is done. Essay can only use the 20 minutes left today.
    entries = schedule(db_connection, user_id)
    assert total_for(entries, "Reading") == 0
    assert [(row["date"], row["minutes"]) for row in entries] == [
        (today, 20), (tomorrow, 100),
    ]


def test_logging_today_moves_task_into_risk(client, db_connection, user_id, today):
    set_availability(client, [250] * 7)
    tomorrow = today + timedelta(days=1)
    add_task(client, "Project", tomorrow, 199)
    # 500 available - 199 due = 301 spare: not at risk.
    assert "Project is at risk" not in page(client, "/tasks")

    project = task_named(db_connection, user_id, "Project")
    # Done earlier: 198 minutes left, 500 still available, 302 spare.
    assert log_work(client, project.id, 20, 1, "earlier").status_code == 302
    assert "Project is at risk" not in page(client, "/tasks")

    # Done today: 196 minutes left, but only 480 available, so 284 spare.
    assert log_work(client, project.id, 20, 2, "today").status_code == 302
    html = page(client, "/tasks")
    assert "Project is at risk" in html
    assert "leaving only 4h 44m to spare" in html


def test_w_01_missing_or_unknown_choice_saves_nothing(
        client, db_connection, user_id, today):
    set_availability(client, [120] * 7)
    add_task(client, "Outline", today + timedelta(days=7), 100)
    outline = task_named(db_connection, user_id, "Outline")
    assert log_work(client, outline.id, 20, 40, "today").status_code == 302
    before = TaskRepository(db_connection).get(user_id, outline.id)

    for choice in (None, "", "tomorrow"):
        response = log_work(client, outline.id, 10, 50, choice)
        assert response.status_code == 400
        assert b"Choose whether the work was done today or earlier." in response.data

    assert TaskRepository(db_connection).get(user_id, outline.id) == before
    assert len(WorkRecordRepository(db_connection).list_for_task(user_id, outline.id)) == 1


def test_w_02_plan_totals_with_work_done_today(client, db_connection, user_id, today):
    set_availability(client, [120] * 7)
    add_task(client, "Draft", today + timedelta(days=7), 120)
    assert total_for(schedule(db_connection, user_id), "Draft") == 120
    draft = task_named(db_connection, user_id, "Draft")

    # Step 1: 30 minutes at 25%.
    assert log_work(client, draft.id, 30, 25, "today").status_code == 302
    saved = TaskRepository(db_connection).get(user_id, draft.id)
    assert (saved.adjusted_estimate, saved.remaining_work) == (120, 90)

    # Step 2: 60 more minutes at 50%.
    assert log_work(client, draft.id, 60, 50, "today").status_code == 302
    saved = TaskRepository(db_connection).get(user_id, draft.id)
    assert (saved.adjusted_estimate, saved.remaining_work) == (150, 75)
    records = WorkRecordRepository(db_connection).list_for_task(user_id, draft.id)
    assert [(r.minutes, r.completion_pct, r.work_date) for r in records] == [
        (30, 25, today), (60, 50, today),
    ]

    # Step 3: the plan assigns the 75 remaining minutes. 90 minutes of
    # today's 120 have been used, so at most 30 are planned for today.
    entries = schedule(db_connection, user_id)
    assert total_for(entries, "Draft") == 75
    assert per_day(entries).get(today, 0) <= 30


def test_w_03_completing_today_removes_scheduled_work(client, db_connection, user_id, today):
    set_availability(client, [60] * 7)
    add_task(client, "Draft", today + timedelta(days=7), 120)
    draft = task_named(db_connection, user_id, "Draft")
    assert log_work(client, draft.id, 30, 25, "today").status_code == 302
    assert total_for(schedule(db_connection, user_id), "Draft") == 90

    assert log_work(client, draft.id, 90, 100, "today").status_code == 302

    saved = TaskRepository(db_connection).get(user_id, draft.id)
    assert (saved.completion_pct, saved.remaining_work) == (100, 0)
    assert saved.completed_at is not None
    assert total_for(schedule(db_connection, user_id), "Draft") == 0


# --- WorkRecordRepository ----------------------------------------------------------

def test_minutes_on_date_counts_only_that_users_work_on_that_day(
        db_connection, user_id, other_user_id, today):
    tasks = TaskRepository(db_connection)
    records = WorkRecordRepository(db_connection)
    now = datetime.now(ZoneInfo(TIMEZONE))

    def new_task(owner):
        task = Task(
            user_id=owner, name="Essay", type="homework", priority="medium",
            deadline=today, original_estimate=600, starting_estimate=600,
            adjusted_estimate=600, remaining_work=600, created_at=now, updated_at=now,
        )
        return tasks.insert(owner, task)

    mine, mine_too, theirs = new_task(user_id), new_task(user_id), new_task(other_user_id)
    records.insert(user_id, WorkRecord(mine, 30, 10, now, work_date=today))
    records.insert(user_id, WorkRecord(mine_too, 45, 10, now, work_date=today))
    records.insert(user_id, WorkRecord(mine, 50, 20, now, work_date=None))
    records.insert(user_id, WorkRecord(
        mine, 70, 30, now, work_date=today - timedelta(days=1)))
    records.insert(other_user_id, WorkRecord(theirs, 500, 10, now, work_date=today))

    assert records.minutes_on_date(user_id, today) == 75
    assert records.minutes_on_date(user_id, today - timedelta(days=1)) == 70
    assert records.minutes_on_date(user_id, today + timedelta(days=1)) == 0
    assert records.minutes_on_date(other_user_id, today) == 500
    assert [record.work_date for record in records.list_for_task(user_id, mine)] == [
        today, None, today - timedelta(days=1),
    ]
