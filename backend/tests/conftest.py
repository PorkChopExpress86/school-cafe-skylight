"""Shared fixtures for the offline test suite.

Every test here runs without network access and without touching the real
./app.db: the SchoolCafe menu fetch is stubbed and the Skylight client is
replaced with an in-memory fake, so the suite is safe to run at any time
and can't write to anyone's real calendar.
"""

from __future__ import annotations

import sys
from datetime import date as date_cls
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lunch_planner import main as fastapi_app  # noqa: E402
from lunch_planner.planner import readback as planner_readback  # noqa: E402
from lunch_planner.publication.skylight_adapter import SkylightCredentials  # noqa: E402
from lunch_planner.school_menu.breakfast import read_breakfast_specials  # noqa: E402
from lunch_planner.school_menu.models import DayMenu, Meal, MenuItem, SchoolCafeConfig, get_week_dates  # noqa: E402
from lunch_planner.school_menu.week_menu import WeekMenuRead  # noqa: E402

# A Wednesday, so get_week_dates() yields a full Mon-Fri around it.
MENU_DATE = "2026-08-12"
ENTREES = ["Cheese Pizza", "Hot Dog"]


class FakeObj:
    """Stand-in for a pyskylight model object."""

    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)

    def __repr__(self) -> str:
        return f"FakeObj({self.__dict__})"


class FakeSkylightClient:
    """In-memory replacement for pyskylight's SkylightClient.

    Records every delete so tests can assert on exactly what was removed,
    and can be told to fail specific recipe/sitting creations to exercise
    the partial-failure paths.
    """

    def __init__(self):
        self.categories = [
            FakeObj(id="cat-lunch", label="Lunch"),
            FakeObj(id="cat-dinner", label="Dinner"),
        ]
        self.recipes: list[FakeObj] = []
        self.sittings: list[FakeObj] = []
        self.deleted_ids: list[str] = []
        self.fail_create_recipe_for: set[str] = set()
        self.fail_create_sitting_for: set[str] = set()
        self.closed = False
        self._next_id = 100

    def _new_id(self) -> str:
        self._next_id += 1
        return str(self._next_id)

    # --- pyskylight surface used by the app -------------------------------

    def list_meal_categories(self, frame_id):
        return self.categories

    def list_recipes(self, frame_id):
        return self.recipes

    def list_sittings(self, frame_id, date_min, date_max):
        return self.sittings

    def create_recipe(self, frame_id, summary, description, meal_category_id):
        if summary in self.fail_create_recipe_for:
            raise RuntimeError(f"simulated create_recipe failure for {summary!r}")
        recipe = FakeObj(id=self._new_id(), summary=summary)
        self.recipes.append(recipe)
        return recipe

    def create_sitting(self, frame_id, date, meal_category_id, meal_recipe_id, extra=None):
        recipe = self.recipe_by_id(meal_recipe_id)
        if recipe is not None and recipe.summary in self.fail_create_sitting_for:
            raise RuntimeError(f"simulated create_sitting failure for {recipe.summary!r}")
        notes = (extra or {}).get("notes", "") if extra else ""
        sitting = FakeObj(
            id=self._new_id(),
            meal_category_id=meal_category_id,
            meal_recipe_id=meal_recipe_id,
            dates=[date],
            notes=notes,
        )
        self.sittings.append(sitting)
        return sitting

    def update_sitting(self, frame_id, sitting_id, **fields):
        sitting = next((s for s in self.sittings if str(s.id) == str(sitting_id)), None)
        if sitting is None:
            raise RuntimeError(f"Sitting {sitting_id} not found")
        for k, v in fields.items():
            setattr(sitting, k, v)
        return sitting

    def delete_sitting(self, frame_id, sitting_id, date):
        self.deleted_ids.append(str(sitting_id))
        self.sittings = [s for s in self.sittings if str(s.id) != str(sitting_id)]

    def close(self):
        self.closed = True

    # --- test helpers -----------------------------------------------------

    def recipe_by_id(self, recipe_id):
        return next((r for r in self.recipes if str(r.id) == str(recipe_id)), None)

    def seed(
        self,
        summary: str,
        category_id: str = "cat-lunch",
        notes: str = "",
        menu_date: str = MENU_DATE,
    ) -> FakeObj:
        """Pre-existing recipe + sitting, as if already on the calendar."""
        recipe = FakeObj(id=self._new_id(), summary=summary)
        self.recipes.append(recipe)
        sitting = FakeObj(
            id=self._new_id(),
            meal_category_id=category_id,
            meal_recipe_id=recipe.id,
            dates=[menu_date],
            notes=notes,
        )
        self.sittings.append(sitting)
        return sitting

    def summaries(self) -> list[str]:
        """Recipe titles of the sittings currently planned, sorted."""
        out = []
        for s in self.sittings:
            recipe = self.recipe_by_id(s.meal_recipe_id)
            out.append(recipe.summary if recipe else "<no recipe>")
        return sorted(out)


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


@pytest.fixture
def app_module(tmp_path, monkeypatch):
    """fastapi_app wired to a throwaway DB, a stubbed menu, and no real env."""
    monkeypatch.setattr(fastapi_app, "DB_PATH", tmp_path / "test.db")
    week = [
        DayMenu(date=d, items=[MenuItem(e, "LUNCH ENTREE") for e in ENTREES])
        for d in get_week_dates(date_cls.fromisoformat(MENU_DATE))
    ]
    monkeypatch.setattr(
        planner_readback,
        "read_week_menu",
        lambda _ref, _db_path: WeekMenuRead(week, None),
    )
    # Keep the Week Planner's Breakfast Special catalog-only so its live fallback never reaches SchoolCafe.
    monkeypatch.setattr(
        planner_readback,
        "read_breakfast_specials",
        lambda dates, db_path, *, live_fallback=False: read_breakfast_specials(dates, db_path),
    )
    # Patch the adapter's narrow providers: the published view is derived from
    # credentials inside skylight_adapter, so a leak would show up here.
    credentials = SkylightCredentials(
        email="test@example.com",
        password="secret",
        frame_id="frame-1",
        base_url="",
    )
    monkeypatch.setattr(fastapi_app, "skylight_frame_id", lambda: credentials.frame_id)
    monkeypatch.setattr(planner_readback, "_published_skylight_config", credentials.published)
    fastapi_app.init_db()
    return fastapi_app


@pytest.fixture
def client(app_module):
    from fastapi.testclient import TestClient

    return TestClient(app_module.app)


@pytest.fixture
def skylight(app_module, monkeypatch):
    fake = FakeSkylightClient()
    monkeypatch.setattr(app_module, "_skylight_login", lambda: fake)
    return fake


@pytest.fixture
def kid_ids(app_module):
    with app_module.get_db() as conn:
        rows = conn.execute("SELECT id, name FROM kids ORDER BY id").fetchall()
    return {r["name"]: r["id"] for r in rows}
