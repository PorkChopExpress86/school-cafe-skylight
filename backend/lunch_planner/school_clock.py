"""The School Clock: the planner's one source of the current School Date and of the time it records."""

from __future__ import annotations

from datetime import date, datetime
from typing import Protocol
from zoneinfo import ZoneInfo

SCHOOL_TIME_ZONE = ZoneInfo("America/Chicago")


class SchoolClock(Protocol):
    """Where the planner reads "today" and "now", reckoned in America/Chicago whatever zone the host runs in."""

    def now(self) -> datetime:
        """The current time as an aware America/Chicago time."""
        ...

    def today(self) -> date:
        """The current School Date."""
        ...


class SystemSchoolClock:
    """The School Clock read from the host's system clock."""

    def now(self) -> datetime:
        return datetime.now(SCHOOL_TIME_ZONE)

    def today(self) -> date:
        return self.now().date()


class FixedSchoolClock:
    """A School Clock that reads one chosen instant until it is set to another."""

    def __init__(self, instant: datetime) -> None:
        self._instant = _chicago(instant)

    def set(self, instant: datetime) -> None:
        """Make the clock read ``instant`` from now on."""
        self._instant = _chicago(instant)

    def now(self) -> datetime:
        return self._instant

    def today(self) -> date:
        return self._instant.date()


def parse_school_date(value: str) -> date:
    """Parse a School Date written YYYY-MM-DD; raises ValueError for anything else."""
    return datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=SCHOOL_TIME_ZONE).date()


def _chicago(instant: datetime) -> datetime:
    if instant.tzinfo is None:
        raise ValueError("A School Clock instant must be timezone-aware.")
    return instant.astimezone(SCHOOL_TIME_ZONE)
