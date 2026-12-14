"""Shared fixtures for the offline test suite.

Every test here runs without network access and without touching the real
./app.db: the SchoolCafe menu fetch is stubbed, the app is built through
create_app with an offline Skylight Connection, and a tripwire fails any test
that reaches the real Skylight login, so the suite is safe to run at any time
and can't write to anyone's real calendar.
"""

from __future__ import annotations

import sqlite3
import sys
import urllib.request
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import date as date_cls
from datetime import datetime
from pathlib import Path

import pytest
from pyskylight import SkylightClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI  # noqa: E402
from in_memory_skylight import InMemorySkylightAdapter, InMemorySkylightConnection  # noqa: E402

from lunch_planner.application import create_app  # noqa: E402
from lunch_planner.menu_catalog.refresh import standard_menu_catalog_refresh  # noqa: E402
from lunch_planner.persistence.connection import get_db  # noqa: E402
from lunch_planner.persistence.schema import init_db  # noqa: E402
from lunch_planner.school_clock import SCHOOL_TIME_ZONE, FixedSchoolClock  # noqa: E402
from lunch_planner.school_menu.breakfast import BreakfastSpecials  # noqa: E402
from lunch_planner.school_menu.models import DayMenu, Meal, MenuItem, SchoolCafeConfig, get_week_dates  # noqa: E402
from lunch_planner.school_menu.week_menu import WeekMenu  # noqa: E402


class OfflineSuiteReachedSkylight(BaseException):
    """Raised when a test reaches the real Skylight login.

    A BaseException, so the login's own retry and the publication workflows'
    ``except Exception`` handlers cannot swallow it and carry on.
    """


class OfflineSuiteReachedSchoolCafe(BaseException):
    """Raised when a test reaches the real SchoolCafé HTTP request; a BaseException for the same reason."""


@pytest.fixture(autouse=True)
def _refuse_real_skylight_login(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise OfflineSuiteReachedSkylight("The offline suite reached Skylight: SkylightClient.login was called.")

    monkeypatch.setattr(SkylightClient, "login", refuse)


@pytest.fixture(autouse=True)
def _refuse_real_school_cafe_request(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise OfflineSuiteReachedSchoolCafe("The offline suite reached SchoolCafé: urllib.request.urlopen was called.")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)


# A Wednesday, so get_week_dates() yields a full Mon-Fri around it.
MENU_DATE = "2026-08-12"
ENTREES = ["Cheese Pizza", "Hot Dog"]


class InMemorySchoolMenuSource:
    """In-memory School Menu Source holding week menus by Meal and School Date.

    Every fetch is recorded as (meal, reference), and `fail` makes fetches raise.
    """

    def __init__(self, config: SchoolCafeConfig | None = SchoolCafeConfig("school-1")) -> None:
        self.current_config = config
        self._errors: dict[Meal | None, Exception] = {}
        self.fetches: list[tuple[Meal, date_cls]] = []
        self._days: dict[tuple[Meal, date_cls], DayMenu] = {}

    def serve(self, meal: Meal, *days: DayMenu) -> InMemorySchoolMenuSource:
        """Hold each day's menu for the Meal; returns self for chaining."""
        for day in days:
            self._days[(meal, day.date)] = day
        return self

    def fail(self, error: Exception, meal: Meal | None = None) -> None:
        """Make fetches of the Meal, or of every Meal when none is given, raise `error`."""
        self._errors[meal] = error

    def config(self) -> SchoolCafeConfig | None:
        return self.current_config

    def fetch_week(self, config: SchoolCafeConfig, meal: Meal, reference: date_cls) -> list[DayMenu]:
        self.fetches.append((meal, reference))
        error = self._errors.get(meal) or self._errors.get(None)
        if error is not None:
            raise error
        return [self._days[(meal, day)] for day in get_week_dates(reference) if (meal, day) in self._days]


@dataclass(frozen=True)
class RouteApplication:
    """The application built from offline collaborators over a throwaway database."""

    app: FastAPI
    DB_PATH: Path
    skylight: InMemorySkylightConnection
    school_menu: InMemorySchoolMenuSource
    school_clock: FixedSchoolClock

    def get_db(self) -> AbstractContextManager[sqlite3.Connection]:
        return get_db(self.DB_PATH)


@pytest.fixture
def app_module(tmp_path):
    """The application built through create_app over a throwaway DB, an in-memory School Menu Source and Skylight.

    Its Skylight Connection opens one shared in-memory Skylight adapter, which the ``skylight``
    fixture returns so route tests can seed and inspect the calendar.
    """
    db_path = tmp_path / "test.db"
    source = InMemorySchoolMenuSource().serve(
        Meal.LUNCH,
        *(
            DayMenu(date=d, items=[MenuItem(e, "LUNCH ENTREE") for e in ENTREES])
            for d in get_week_dates(date_cls.fromisoformat(MENU_DATE))
        ),
    )
    skylight = InMemorySkylightConnection()
    school_clock = FixedSchoolClock(datetime(2026, 8, 12, 12, 0, tzinfo=SCHOOL_TIME_ZONE))
    week_menu = WeekMenu(source)
    breakfast_specials = BreakfastSpecials(week_menu)
    app = create_app(
        lambda: db_path,
        skylight=skylight,
        week_menu=week_menu,
        breakfast_specials=breakfast_specials,
        school_clock=school_clock,
        refresh_factory=lambda path: standard_menu_catalog_refresh(
            path, source, skylight, breakfast_specials, school_clock
        ),
        report_failure=lambda _message: None,
        static_dir=tmp_path / "no-static",
        allowed_hosts=["localhost", "127.0.0.1"],
    )
    init_db(db_path)
    return RouteApplication(app, db_path, skylight, source, school_clock)


@pytest.fixture
def client(app_module):
    from fastapi.testclient import TestClient

    return TestClient(app_module.app, base_url="http://localhost")


@pytest.fixture
def skylight(app_module) -> InMemorySkylightAdapter:
    return app_module.skylight.adapter


@pytest.fixture
def kid_ids(app_module):
    with app_module.get_db() as conn:
        rows = conn.execute("SELECT id, name FROM kids ORDER BY id").fetchall()
    return {r["name"]: r["id"] for r in rows}
