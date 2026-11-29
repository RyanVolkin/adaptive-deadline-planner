from dataclasses import dataclass
from datetime import date, datetime


@dataclass
class WorkRecord:
    task_id: int
    minutes: int
    completion_pct: int
    created_at: datetime
    id: int | None = None
    # AI-generated code (Claude Opus 5.5). Prompt and response: Prompts/prompt1.txt
    # The local date the work was done when the user chose "Done today";
    # None when the work was done on an earlier day.
    work_date: date | None = None
