# AI-generated code (Claude Opus 5.5). Prompt and response: Prompts/prompt1.txt
# One place to build the schedule service, so every page uses the same risk
# detector, the same work records and the same local date.
from datetime import datetime
from zoneinfo import ZoneInfo

from flask import current_app

from app.domain.risk import RiskDetector
from app.domain.scheduling import Scheduler
from app.repositories import (
    AvailabilityRepository,
    ScheduleRepository,
    TaskRepository,
    WorkRecordRepository,
)
from app.services.availability_service import AvailabilityService
from app.services.schedule_service import ScheduleService


def local_now():
    return datetime.now(ZoneInfo(current_app.config["APP_TIMEZONE"]))


def local_today():
    return local_now().date()


def build_schedule_service(connection, transaction_for_user=None):
    availability_service = AvailabilityService(
        AvailabilityRepository(connection), None, transaction_for_user
    )
    return ScheduleService(
        TaskRepository(connection),
        availability_service,
        ScheduleRepository(connection),
        Scheduler(),
        risk_detector=RiskDetector(),
        clock=local_today,
        work_records=WorkRecordRepository(connection),
    )
