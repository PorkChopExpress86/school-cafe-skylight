"""One fixed School Clock for tests that need a time to store, and its instant."""

from __future__ import annotations

from datetime import datetime

from lunch_planner.school_clock import SCHOOL_TIME_ZONE, FixedSchoolClock

NOW = datetime(2026, 8, 12, 9, 0, tzinfo=SCHOOL_TIME_ZONE)
CLOCK = FixedSchoolClock(NOW)
