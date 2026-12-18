from datetime import UTC, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from .store import Store


CENTRAL = ZoneInfo("America/Chicago")
DAY_CAP = 100
MONTH_CAP = 3000
EVALUATION_CAP = 200


class BudgetExceeded(Exception):
    pass


class Balance(BaseModel):
    day_remaining_cents: int
    month_remaining_cents: int
    evaluations_remaining: int
    day_used_cents: int
    month_used_cents: int


def periods(now: datetime) -> tuple[str, str]:
    day = now.astimezone(CENTRAL).date().isoformat()
    return day, day[:7]


class Budget:
    def __init__(self, store: Store):
        self.store = store

    def balance(self, now: datetime | None = None) -> Balance:
        day, month = periods(now or datetime.now(UTC))
        with self.store.connect() as db:
            return self._balance(db, day, month)

    def _balance(self, db, day, month):
        daily, monthly, evaluations = db.execute("""
            SELECT COALESCE(SUM(CASE WHEN central_day = :day THEN COALESCE(actual_cents, reserved_cents) END), 0),
                   COALESCE(SUM(COALESCE(actual_cents, reserved_cents)), 0),
                   COALESCE(SUM(CASE WHEN central_day = :day THEN evaluation END), 0)
            FROM usage WHERE central_month = :month
        """, {"day": day, "month": month}).fetchone()
        return Balance(day_remaining_cents=DAY_CAP - daily, month_remaining_cents=MONTH_CAP - monthly,
                       evaluations_remaining=EVALUATION_CAP - evaluations,
                       day_used_cents=daily, month_used_cents=monthly)

    def reserve(self, *, feature: str, price_version: str, cents: int | None,
                evaluation: bool, now: datetime | None = None,
                keep_day_cents: int = 0, keep_month_cents: int = 0) -> str:
        if cents is None or not price_version:
            raise BudgetExceeded("A known price and cost bound are required.")
        if cents < 0:
            raise ValueError("Cost cannot be negative.")
        # Take the dispatch timestamp after acquiring the write lock.
        with self.store.connect(write=True) as db:
            day, month = periods(now or datetime.now(UTC))
            remaining = self._balance(db, day, month)
            if cents > min(remaining.day_remaining_cents - keep_day_cents,
                           remaining.month_remaining_cents - keep_month_cents):
                raise BudgetExceeded("Simulated cost would exceed the daily or monthly budget.")
            if evaluation and remaining.evaluations_remaining < 1:
                raise BudgetExceeded("The simulated daily evaluation limit has been reached.")
            attempt = str(uuid4())
            db.execute("INSERT INTO usage VALUES (?, ?, ?, ?, ?, ?, NULL, ?)",
                       (attempt, feature, price_version, day, month, cents, evaluation))
            return attempt

    def reconcile(self, attempt: str, charged_cents: int):
        with self.store.connect(write=True) as db:
            row = db.execute("SELECT reserved_cents, actual_cents FROM usage WHERE attempt_id = ?",
                             (attempt,)).fetchone()
            if row is None:
                raise KeyError(attempt)
            reserved, actual = row
            if not 0 <= charged_cents <= reserved:
                raise ValueError("Usage exceeds the reservation or is invalid.")
            if actual is not None and actual != charged_cents:
                raise ValueError("This attempt has already been reconciled.")
            if actual is None:
                db.execute("UPDATE usage SET actual_cents = ? WHERE attempt_id = ?", (charged_cents, attempt))
