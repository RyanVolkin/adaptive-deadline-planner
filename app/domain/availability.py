from dataclasses import dataclass
from datetime import date

WEEKDAYS = ("Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday")
MAX_MINUTES_PER_DAY = 1440 # 24 * 60 = 1440


# AI-generated code (Claude Opus 5.5). Prompt and response: Prompts/prompt2.txt
@dataclass(frozen=True)
class TimeToday:
    """Today's saved availability and how much was logged as done today."""
    day: date
    available: int
    used: int

    @property
    def left(self):
        return max(0, self.available - self.used)

    @property
    def over(self):
        return max(0, self.used - self.available)
