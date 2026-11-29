# AI-generated code (Claude Opus 5.5). Prompt and response: Prompts/prompt1.txt
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import groupby

from app.domain.task import Task


# ALERT-2: a deadline is at risk when the spare time left before it is this
# many minutes or fewer (TC-5.03: a 300-minute buffer is at risk, 301 is not).
RISK_BUFFER_MINUTES = 300

MISSED = "missed"
AT_RISK = "at_risk"


def format_minutes(total):
    hours, minutes = divmod(abs(total), 60)
    return f"{hours}h {minutes:02d}m"


def format_day(day):
    return f"{day.strftime('%b')} {day.day}"


@dataclass(frozen=True)
class DeadlineAlert:
    kind: str
    task: Task
    message: str
    buffer: int | None = None


class RiskDetector:
    """Finds missed deadlines and deadlines without enough spare time."""

    def __init__(self, buffer_minutes=RISK_BUFFER_MINUTES):
        self.buffer_minutes = buffer_minutes

    def missed_deadlines(self, tasks, today):
        missed = sorted(
            (task for task in tasks
             if not task.is_complete() and task.deadline < today),
            key=lambda task: (task.deadline, task.id),
        )
        return [
            DeadlineAlert(
                MISSED, task,
                f"{task.name} was due {format_day(task.deadline)} and is not "
                "finished. Edit the task to choose a new deadline.",
            )
            for task in missed
        ]

    def at_risk_tasks(self, tasks, availability, today, minutes_used_today=0):
        upcoming = sorted(
            (task for task in tasks
             if not task.is_complete()
             and task.remaining_work > 0
             and task.deadline >= today),
            key=lambda task: (task.deadline, task.id),
        )
        alerts = []
        available = 0
        work_due = 0
        next_day = today
        # Check each deadline against all work due on or before it, using the
        # time available from today through that deadline.
        for deadline, group in groupby(upcoming, key=lambda task: task.deadline):
            group = list(group)
            while next_day <= deadline:
                available += self._capacity(
                    availability, next_day, today, minutes_used_today
                )
                next_day += timedelta(days=1)
            work_due += sum(task.remaining_work for task in group)
            buffer = available - work_due
            if buffer <= self.buffer_minutes:
                alerts.extend(
                    DeadlineAlert(
                        AT_RISK, task,
                        self._risk_message(task, deadline, work_due, available, buffer),
                        buffer,
                    )
                    for task in group
                )
        return alerts

    @staticmethod
    def _capacity(availability, day, today, minutes_used_today):
        capacity = availability[day.weekday()]
        if day == today:
            capacity -= minutes_used_today
        return max(0, capacity)

    @staticmethod
    def _risk_message(task, deadline, work_due, available, buffer):
        if buffer < 0:
            spare = f"you are short by {format_minutes(buffer)}"
        else:
            spare = f"leaving only {format_minutes(buffer)} to spare"
        return (
            f"{task.name} is at risk: {format_minutes(work_due)} of work is due "
            f"by {format_day(deadline)} and {format_minutes(available)} is "
            f"available, {spare}."
        )
