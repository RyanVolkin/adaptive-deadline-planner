# AI-generated tests (Claude Opus 5.5). Prompt and response: Prompts/prompt1.txt
# Unit tests for the "Done today" / "Done earlier" choice on Log Work. Work
# done today is taken out of today's availability before the day is replanned.
# Based on W-01, W-02 and W-03 in the functional testing document.
from contextlib import nullcontext
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app import create_app
from app.domain.estimation import EstimationEngine
from app.domain.risk import RiskDetector
from app.domain.scheduling import ScheduleEntry, Scheduler
from app.domain.task import Task
from app.routes import tasks as task_routes
from app.services.progress_service import ProgressService
from app.services.schedule_service import ScheduleService
from tests.fake_auth import FakeAuthClient


TODAY = date(2026, 11, 17)
NOW = datetime(2026, 11, 17, 15, tzinfo=timezone.utc)
USER_ID = "test-user"


def make_task(task_id=1, deadline=TODAY + timedelta(days=1), remaining_work=240,
              completion_pct=0, starting=None, name=None):
    starting = starting or remaining_work
    return Task(
        id=task_id, user_id=USER_ID, name=name or f"Task {task_id}",
        type="homework", priority="medium", deadline=deadline,
        original_estimate=starting, starting_estimate=starting,
        adjusted_estimate=starting, remaining_work=remaining_work,
        completion_pct=completion_pct,
        created_at=NOW - timedelta(days=2), updated_at=NOW - timedelta(days=2),
    )


def minutes_on(entries, day):
    return sum(entry.minutes for entry in entries if entry.date == day)


# --- Scheduler ---------------------------------------------------------------

def test_scheduler_takes_work_done_today_out_of_todays_capacity():
    # Ryan's example: 120 minutes a day, 180 minutes left, due tomorrow.
    task = make_task(remaining_work=180)

    earlier = Scheduler().generate([task], [120] * 7, TODAY, set())
    today = Scheduler().generate(
        [task], [120] * 7, TODAY, set(), minutes_used_today=60
    )

    assert minutes_on(earlier, TODAY) == 120
    assert today == [
        ScheduleEntry(TODAY, 1, 60),
        ScheduleEntry(TODAY + timedelta(days=1), 1, 120),
    ]


def test_scheduler_default_is_unchanged():
    task = make_task(remaining_work=180)

    assert Scheduler().generate([task], [120] * 7, TODAY, set()) == \
        Scheduler().generate([task], [120] * 7, TODAY, set(), minutes_used_today=0)


def test_scheduler_schedules_nothing_today_when_all_time_was_used():
    task = make_task(remaining_work=100, deadline=TODAY + timedelta(days=2))

    entries = Scheduler().generate(
        [task], [120] * 7, TODAY, set(), minutes_used_today=500
    )

    assert minutes_on(entries, TODAY) == 0
    assert sum(entry.minutes for entry in entries) == 100


def test_scheduler_only_reduces_today_not_the_same_weekday_next_week():
    task = make_task(remaining_work=200, deadline=TODAY + timedelta(days=7))
    availability = [0] * 7
    availability[TODAY.weekday()] = 120

    entries = Scheduler().generate(
        [task], availability, TODAY, set(), minutes_used_today=120
    )

    assert entries == [ScheduleEntry(TODAY + timedelta(days=7), 1, 120)]


def test_scheduler_today_reduction_with_several_tasks_keeps_daily_limit():
    tasks = [
        make_task(1, TODAY + timedelta(days=1), 150),
        make_task(2, TODAY + timedelta(days=3), 150),
    ]

    entries = Scheduler().generate(
        tasks, [120] * 7, TODAY, set(), minutes_used_today=90
    )

    assert minutes_on(entries, TODAY) <= 30
    for offset in range(1, 4):
        assert minutes_on(entries, TODAY + timedelta(days=offset)) <= 120


# --- ScheduleService ---------------------------------------------------------

@pytest.fixture
def schedule_parts():
    tasks = [make_task(remaining_work=180)]
    task_repo = Mock()
    task_repo.list_incomplete.return_value = tasks
    availability_service = Mock()
    availability_service.has_availability.return_value = True
    availability_service.get_week.return_value = [120] * 7
    schedule_repo = Mock()
    work_records = Mock()
    work_records.minutes_on_date.return_value = 60
    return SimpleNamespace(
        tasks=tasks, task_repo=task_repo, availability=availability_service,
        schedule_repo=schedule_repo, work_records=work_records,
    )


def build_service(parts, scheduler=None, detector=None, work_records="default"):
    return ScheduleService(
        parts.task_repo, parts.availability, parts.schedule_repo,
        scheduler or Scheduler(), risk_detector=detector, clock=lambda: TODAY,
        work_records=parts.work_records if work_records == "default" else work_records,
    )


def test_regenerate_reads_todays_logged_minutes_and_passes_them_on(schedule_parts):
    scheduler = Mock(wraps=Scheduler())
    detector = Mock(wraps=RiskDetector())
    service = build_service(schedule_parts, scheduler, detector)

    service.regenerate(USER_ID)

    schedule_parts.work_records.minutes_on_date.assert_called_once_with(USER_ID, TODAY)
    assert scheduler.generate.call_args.kwargs == {"minutes_used_today": 60}
    assert detector.at_risk_tasks.call_args.kwargs == {"minutes_used_today": 60}
    saved = schedule_parts.schedule_repo.replace_for_user.call_args.args[1]
    assert minutes_on(saved, TODAY) == 60


def test_regenerate_without_work_records_uses_full_day(schedule_parts):
    service = build_service(schedule_parts, work_records=None)

    service.regenerate(USER_ID)

    saved = schedule_parts.schedule_repo.replace_for_user.call_args.args[1]
    assert minutes_on(saved, TODAY) == 120


def test_regenerate_marks_task_at_risk_after_work_done_today(schedule_parts):
    # 180 left, due tomorrow. Without today's work: 240 available, 60 spare.
    # After 60 minutes logged today: 180 available, 0 spare.
    service = build_service(schedule_parts, detector=RiskDetector())

    alerts = service.get_alerts(USER_ID)

    assert [alert.buffer for alert in alerts] == [0]
    schedule_parts.work_records.minutes_on_date.assert_called_once_with(USER_ID, TODAY)


def test_get_alerts_includes_missed_and_at_risk_with_real_detector(schedule_parts):
    overdue = make_task(2, TODAY - timedelta(days=1), 60, name="Late")
    schedule_parts.task_repo.list_incomplete.return_value = [
        schedule_parts.tasks[0], overdue,
    ]
    service = build_service(schedule_parts, detector=RiskDetector())

    alerts = service.get_alerts(USER_ID)

    assert [(alert.kind, alert.task.id) for alert in alerts] == [
        ("missed", 2), ("at_risk", 1),
    ]


def test_get_alerts_without_availability_skips_work_records(schedule_parts):
    schedule_parts.availability.has_availability.return_value = False
    service = build_service(schedule_parts, detector=RiskDetector())

    assert service.get_alerts(USER_ID) == []
    schedule_parts.work_records.minutes_on_date.assert_not_called()


# --- ProgressService ----------------------------------------------------------

@pytest.fixture
def progress_parts():
    task = make_task(remaining_work=240)
    tasks = Mock()
    tasks.get.return_value = task
    work_records = Mock()
    work_records.sum_minutes.return_value = 60
    schedules = Mock()
    service = ProgressService(
        tasks, work_records, EstimationEngine(), schedules,
        lambda: nullcontext(), clock=lambda: NOW,
    )
    return SimpleNamespace(service=service, task=task, tasks=tasks,
                           work_records=work_records, schedules=schedules)


def saved_record(parts):
    return parts.work_records.insert.call_args.args[1]


def test_done_today_saves_todays_date(progress_parts):
    progress_parts.service.record_work(USER_ID, 1, 60, 25, done_today=True)

    record = saved_record(progress_parts)
    assert (record.minutes, record.completion_pct, record.work_date) == (60, 25, NOW.date())
    progress_parts.schedules.regenerate.assert_called_once_with(USER_ID)


def test_done_earlier_saves_no_work_date(progress_parts):
    progress_parts.service.record_work(USER_ID, 1, 60, 25, done_today=False)

    assert saved_record(progress_parts).work_date is None
    progress_parts.schedules.regenerate.assert_called_once_with(USER_ID)


def test_done_today_is_the_default(progress_parts):
    progress_parts.service.record_work(USER_ID, 1, 60, 25)

    assert saved_record(progress_parts).work_date == NOW.date()


def test_done_today_and_earlier_update_the_task_the_same_way(progress_parts):
    # Choosing today or earlier changes the schedule, not the estimates.
    first = progress_parts.service.record_work(USER_ID, 1, 60, 25, done_today=True)
    values = (first.adjusted_estimate, first.remaining_work, first.completion_pct)
    progress_parts.tasks.get.return_value = make_task(remaining_work=240)

    second = progress_parts.service.record_work(USER_ID, 1, 60, 25, done_today=False)

    assert (second.adjusted_estimate, second.remaining_work,
            second.completion_pct) == values == (240, 180, 25)


@pytest.mark.parametrize("value", ["today", "earlier", None, 1, 0])
def test_done_today_must_be_true_or_false(progress_parts, value):
    with pytest.raises(ValueError) as error:
        progress_parts.service.record_work(USER_ID, 1, 60, 25, done_today=value)

    assert "done_today" in error.value.args[0]
    progress_parts.work_records.insert.assert_not_called()
    progress_parts.schedules.regenerate.assert_not_called()


def test_completing_a_task_today_also_saves_todays_date(progress_parts):
    # W-03: finishing a task still records when the work was done.
    progress_parts.work_records.sum_minutes.return_value = 240

    task = progress_parts.service.record_work(USER_ID, 1, 240, 100, done_today=True)

    assert task.is_complete()
    assert saved_record(progress_parts).work_date == NOW.date()


# --- Log Work page -------------------------------------------------------------

def make_client(monkeypatch, service):
    monkeypatch.setattr(task_routes, "_progress_service", lambda: service)
    app = create_app({
        "TESTING": True, "SECRET_KEY": "test", "SUPABASE_CLIENT": FakeAuthClient(),
    })
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = USER_ID
    return client


def page_service():
    task = SimpleNamespace(id=1, name="Draft", completion_pct=25,
                           remaining_work=90, deadline=date(2026, 12, 1))
    tasks = Mock()
    tasks.list_incomplete.return_value = [task]
    # Updated by AI (Claude Opus 5.5), Prompts/prompt2.txt: schedules added.
    schedules = Mock()
    schedules.get_time_today.return_value = None
    return SimpleNamespace(tasks=tasks, record_work=Mock(), schedules=schedules)


def csrf_token(client):
    client.get("/tasks/log-work")
    with client.session_transaction() as session:
        return session["csrf_token"]


def post_work(client, **fields):
    data = {"csrf_token": csrf_token(client), "minutes": "30", "completion_pct": "50"}
    data.update(fields)
    return client.post("/tasks/1/log-work", data=data)


def test_log_work_form_shows_both_choices_with_today_selected(monkeypatch):
    client = make_client(monkeypatch, page_service())

    html = client.get("/tasks/log-work").data.decode()

    assert "When did you do this work?" in html
    assert 'type="radio" value="today"' in html
    assert 'type="radio" value="earlier"' in html
    assert "Done today" in html and "Done earlier" in html
    today_input = html[html.index('id="done-today-1"'):html.index("Done today")]
    earlier_input = html[html.index('id="done-earlier-1"'):html.index("Done earlier")]
    assert "checked" in today_input
    assert "checked" not in earlier_input


@pytest.mark.parametrize("choice, done_today", [("today", True), ("earlier", False)])
def test_log_work_passes_the_choice_to_the_service(monkeypatch, choice, done_today):
    service = page_service()
    client = make_client(monkeypatch, service)

    response = post_work(client, done_when=choice)

    assert response.status_code == 302
    service.record_work.assert_called_once_with(
        USER_ID, 1, 30, 50, done_today=done_today
    )


@pytest.mark.parametrize("fields", [{}, {"done_when": ""}, {"done_when": "yesterday"},
                                    {"done_when": "TODAY"}])
def test_log_work_rejects_missing_or_unknown_choice(monkeypatch, fields):
    service = page_service()
    client = make_client(monkeypatch, service)

    response = post_work(client, **fields)

    assert response.status_code == 400
    assert b"Choose whether the work was done today or earlier." in response.data
    service.record_work.assert_not_called()


def test_log_work_error_keeps_done_earlier_selected(monkeypatch):
    service = page_service()
    service.record_work.side_effect = ValueError({
        "completion_pct": "Completion cannot go backwards.",
    })
    client = make_client(monkeypatch, service)

    html = post_work(client, done_when="earlier", completion_pct="10").data.decode()

    earlier_input = html[html.index('id="done-earlier-1"'):html.index("Done earlier")]
    today_input = html[html.index('id="done-today-1"'):html.index("Done today")]
    assert "checked" in earlier_input
    assert "checked" not in today_input


def test_log_work_reports_choice_and_number_errors_together(monkeypatch):
    service = page_service()
    client = make_client(monkeypatch, service)

    response = post_work(client, minutes="1.5", done_when="later")

    assert response.status_code == 400
    assert b"Enter a whole number of minutes" in response.data
    assert b"Choose whether the work was done today or earlier." in response.data
    service.record_work.assert_not_called()
