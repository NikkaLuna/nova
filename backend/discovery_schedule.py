"""Central-time schedule shared by Settings and the background runner."""
from datetime import UTC, datetime, time, timedelta
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from .budget import CENTRAL


class DiscoverySchedule(BaseModel):
    frequency: Literal["disabled", "weekly", "daily", "twice_daily"] = "weekly"
    weekdays: list[int] = Field(default_factory=lambda: [5], max_length=7)
    times: list[str] = Field(default_factory=lambda: ["08:30"], max_length=2)

    @model_validator(mode="after")
    def valid_schedule(self):
        if self.frequency == "disabled":
            return self
        if not self.weekdays or len(set(self.weekdays)) != len(self.weekdays) or any(
            not 0 <= day <= 6 for day in self.weekdays
        ) or (self.frequency == "weekly" and len(self.weekdays) != 1):
            raise ValueError("Select a valid day for weekly discovery, or one or more days for daily discovery.")
        if len(self.times) != (2 if self.frequency == "twice_daily" else 1) or len(set(self.times)) != len(self.times):
            raise ValueError("Choose distinct discovery times for this frequency.")
        for value in self.times:
            if len(value) != 5 or time.fromisoformat(value).strftime("%H:%M") != value:
                raise ValueError("Enter discovery times as hours and minutes.")
        self.weekdays.sort()
        self.times.sort()
        return self

    def slots(self, now: datetime, *, future=False):
        if self.frequency == "disabled":
            return
        day = now.astimezone(CENTRAL).date()
        for offset in range(8):
            date = day + timedelta(days=offset if future else -offset)
            if date.weekday() in self.weekdays:
                # First occurrence on fallback. On spring-forward, a nonexistent time moves forward by the gap.
                planned_times = {datetime.combine(date, time.fromisoformat(value), tzinfo=CENTRAL).astimezone(UTC)
                                 for value in self.times}
                for planned in sorted(planned_times, reverse=not future):
                    if (future and planned > now) or (not future and planned <= now):
                        yield planned
