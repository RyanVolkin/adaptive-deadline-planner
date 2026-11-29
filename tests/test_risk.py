# AI-generated tests (Claude Opus 5.5). Prompt and response: Prompts/prompt1.txt
# Unit tests for RiskDetector, based on the functional test cases in
# "Adaptive Deadline Planner Functional Testing" (TC-3.02, TC-5.01, TC-5.03,
# TC-5.05) and on the "done today" work-logging change.
from datetime import date, datetime, timedelta

import pytest

from app.domain.risk import (
    AT_RISK,
    MISSED,
    RISK_BUFFER_MINUTES,
    DeadlineAlert,
    RiskDetector,
    format_minutes,
)
from app.domain.task import Task


TODAY = date(2026, 11, 17)  # a Tuesday


def make_task(task_id, deadline, remaining_work, name=None, completion_pct=0):
    return Task(
        id=task_id,
        user_id="user",
        name=name or f"Task {task_id}",
        type="homework",
        priority="medium",
        deadline=deadline,
        original_estimate=max(remaining_work, 1),
        starting_estimate=max(remaining_work, 1),
        adjusted_estimate=max(remaining_work, 1),
        remaining_work=remaining_work,
        completion_pct=completion_pct,
        created_at=datetime(2026, 11, 1),
        updated_at=datetime(2026, 11, 1),
    )


def days(n):
    return TODAY + timedelta(days=n)


def only_on(day, minutes):
    """Weekly availability with minutes on one weekday and 0 on the rest."""
    week = [0] * 7
    week[day.weekday()] = minutes
    return week


def at_risk_ids(alerts):
    return [alert.task.id for alert in alerts]


# --- TC-5.03: mark a deadline at risk at the 300-minute boundary -------------

@pytest.mark.parametrize("estimate, buffer, expected_at_risk", [
    (500, 300, True),   # step 1: 800 - 500 = 300 -> at risk
    (499, 301, False),  # step 2: 800 - 499 = 301 -> no longer at risk
    (501, 299, True),   # step 3: 800 - 501 = 299 -> at risk again
])
def test_tc_5_03_buffer_boundary(estimate, buffer, expected_at_risk):
    edge = make_task(1, days(1), estimate, name="Edge task")
    availability = only_on(days(1), 800)

    alerts = RiskDetector().at_risk_tasks([edge], availability, TODAY)

    assert (at_risk_ids(alerts) == [1]) is expected_at_risk
    if expected_at_risk:
        assert alerts[0].kind == AT_RISK
        assert alerts[0].buffer == buffer


def test_threshold_is_300_minutes():
    assert RISK_BUFFER_MINUTES == 300


# --- TC-5.01: tasks due together share the available time --------------------

def test_tc_5_01_a_and_b_at_risk_c_is_not():
    tasks = [
        make_task(1, days(5), 240, name="Assignment A"),
        make_task(2, days(5), 240, name="Assignment B"),
        make_task(3, days(10), 120, name="Assignment C"),
    ]

    alerts = RiskDetector().at_risk_tasks(tasks, [120] * 7, TODAY)

    # 6 days x 120 = 720 available through day 5, minus 480 due = 240 buffer.
    assert at_risk_ids(alerts) == [1, 2]
    assert all(alert.buffer == 240 for alert in alerts)
    # Through day 10: 11 x 120 = 1320 available, 600 due, buffer 720.


def test_tc_5_01_alert_message_explains_the_numbers():
    tasks = [
        make_task(1, days(5), 240, name="Assignment A"),
        make_task(2, days(5), 240, name="Assignment B"),
    ]

    alert = RiskDetector().at_risk_tasks(tasks, [120] * 7, TODAY)[0]

    assert alert.message == (
        "Assignment A is at risk: 8h 00m of work is due by Nov 22 and "
        "12h 00m is available, leaving only 4h 00m to spare."
    )


def test_earlier_deadlines_use_up_time_for_later_ones():
    # Alone, the later task has 5 x 120 - 200 = 400 spare minutes. The
    # earlier task uses 240 of that time, leaving 160, so it is at risk.
    tasks = [
        make_task(1, days(1), 240),
        make_task(2, days(4), 200),
    ]

    alerts = RiskDetector().at_risk_tasks(tasks, [120] * 7, TODAY)

    assert at_risk_ids(alerts) == [1, 2]
    assert [alert.buffer for alert in alerts] == [0, 160]


def test_later_deadline_with_enough_time_is_not_flagged():
    tasks = [
        make_task(1, days(1), 240),
        make_task(2, days(30), 60),
    ]

    alerts = RiskDetector().at_risk_tasks(tasks, [120] * 7, TODAY)

    assert at_risk_ids(alerts) == [1]


def test_short_of_time_message_uses_shortfall():
    task = make_task(1, TODAY, 200, name="Lab")

    alert = RiskDetector().at_risk_tasks([task], [120] * 7, TODAY)[0]

    assert alert.buffer == -80
    assert "you are short by 1h 20m" in alert.message


# --- TC-3.02: a task due today with a 1-minute estimate is at risk ------------

def test_tc_3_02_task_due_today_is_at_risk():
    task = make_task(1, TODAY, 1, name="A" * 100)

    alerts = RiskDetector().at_risk_tasks([task], [120] * 7, TODAY)

    assert at_risk_ids(alerts) == [1]
    assert alerts[0].buffer == 119


def test_plenty_of_time_gives_no_alerts():
    task = make_task(1, days(14), 90, name="Essay draft")  # TC-3.01

    assert RiskDetector().at_risk_tasks([task], [120] * 7, TODAY) == []


def test_zero_availability_marks_every_task_at_risk():
    tasks = [make_task(1, days(3), 30), make_task(2, days(9), 30)]

    alerts = RiskDetector().at_risk_tasks(tasks, [0] * 7, TODAY)

    assert at_risk_ids(alerts) == [1, 2]


def test_at_risk_ignores_completed_and_overdue_tasks():
    tasks = [
        make_task(1, days(1), 0, completion_pct=100),
        make_task(2, days(-1), 500),
        make_task(3, days(10), 60),
    ]

    assert RiskDetector().at_risk_tasks(tasks, [120] * 7, TODAY) == []


def test_at_risk_with_no_tasks():
    assert RiskDetector().at_risk_tasks([], [120] * 7, TODAY) == []


def test_alerts_are_ordered_by_deadline_then_id():
    tasks = [
        make_task(9, days(2), 200),
        make_task(4, days(1), 200),
        make_task(2, days(2), 200),
    ]

    alerts = RiskDetector().at_risk_tasks(tasks, [60] * 7, TODAY)

    assert at_risk_ids(alerts) == [4, 2, 9]


def test_custom_buffer_threshold():
    task = make_task(1, days(1), 100)

    assert RiskDetector(buffer_minutes=0).at_risk_tasks(
        [task], [120] * 7, TODAY
    ) == []
    assert at_risk_ids(RiskDetector(buffer_minutes=140).at_risk_tasks(
        [task], [120] * 7, TODAY
    )) == [1]


# --- Work logged as "done today" uses up today's time -------------------------

def test_minutes_used_today_reduce_the_buffer():
    # TC-5.03 step 2 numbers with today's weekday holding the 800 minutes:
    # 301 spare minutes, then 1 minute logged today makes it 300.
    edge = make_task(1, TODAY, 499)
    availability = only_on(TODAY, 800)
    detector = RiskDetector()

    assert detector.at_risk_tasks([edge], availability, TODAY) == []
    alerts = detector.at_risk_tasks(
        [edge], availability, TODAY, minutes_used_today=1
    )
    assert at_risk_ids(alerts) == [1]
    assert alerts[0].buffer == 300


def test_minutes_used_today_cannot_make_today_negative():
    task = make_task(1, days(1), 100)

    alerts = RiskDetector().at_risk_tasks(
        [task], [120] * 7, TODAY, minutes_used_today=10_000
    )

    # Today counts as 0, not -9880; tomorrow still has 120.
    assert alerts[0].buffer == 20


def test_minutes_used_today_only_affect_today():
    # Same weekday next week keeps its full availability.
    task = make_task(1, days(7), 250)
    availability = only_on(TODAY, 500)

    alerts = RiskDetector().at_risk_tasks(
        [task], availability, TODAY, minutes_used_today=500
    )

    # Today: 500 - 500 = 0. Next week's same weekday: 500. 500 - 250 = 250.
    assert alerts[0].buffer == 250


# --- TC-5.05: missed deadlines ------------------------------------------------

def test_tc_5_05_incomplete_task_past_its_deadline_is_missed():
    task = make_task(1, days(-1), 180, name="Task 1")

    alerts = RiskDetector().missed_deadlines([task], TODAY)

    assert alerts == [DeadlineAlert(
        MISSED, task,
        "Task 1 was due Nov 16 and is not finished. "
        "Edit the task to choose a new deadline.",
    )]


def test_task_due_today_is_not_missed():
    assert RiskDetector().missed_deadlines([make_task(1, TODAY, 60)], TODAY) == []


def test_completed_task_past_deadline_is_not_missed():
    task = make_task(1, days(-3), 0, completion_pct=100)

    assert RiskDetector().missed_deadlines([task], TODAY) == []


def test_missed_deadlines_are_ordered_oldest_first():
    tasks = [make_task(1, days(-1), 60), make_task(2, days(-5), 60),
             make_task(3, days(4), 60)]

    alerts = RiskDetector().missed_deadlines(tasks, TODAY)

    assert [alert.task.id for alert in alerts] == [2, 1]


def test_alert_exposes_task_and_message_for_templates():
    task = make_task(7, days(-1), 60)

    alert = RiskDetector().missed_deadlines([task], TODAY)[0]

    assert alert.task is task
    assert alert.kind == MISSED
    assert alert.buffer is None
    with pytest.raises(AttributeError):
        alert.message = "changed"  # alerts are immutable


@pytest.mark.parametrize("minutes, text", [
    (0, "0h 00m"), (59, "0h 59m"), (60, "1h 00m"), (725, "12h 05m"), (-80, "1h 20m"),
])
def test_format_minutes(minutes, text):
    assert format_minutes(minutes) == text
