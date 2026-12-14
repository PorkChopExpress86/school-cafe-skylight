"""Behavior tests for the deep Week Menu interface."""

from __future__ import annotations

from datetime import date

from conftest import InMemorySchoolMenuSource
from school_time import NOW

from lunch_planner.menu_catalog.persistence import clear_menu_override, set_menu_override
from lunch_planner.persistence.schema import init_db
from lunch_planner.school_menu.models import DayMenu, Meal, MenuItem
from lunch_planner.school_menu.week_menu import WeekMenu

REFERENCE = date(2026, 8, 24)


def _source(config_missing: bool = False) -> InMemorySchoolMenuSource:
    source = InMemorySchoolMenuSource(None) if config_missing else InMemorySchoolMenuSource()
    return source.serve(Meal.LUNCH, DayMenu(REFERENCE, [MenuItem("CHEESE PIZZA", "LUNCH ENTREE")])).serve(
        Meal.BREAKFAST, DayMenu(REFERENCE, [MenuItem("FRENCH TOAST STICKS", "BREAKFAST ENTREE")])
    )


def test_week_menu_reports_an_unconfigured_source_without_fetching() -> None:
    source = _source(config_missing=True)

    result = WeekMenu(source).read(REFERENCE)

    assert result.days is None
    assert result.source_config is None
    assert result.error == "SCHOOL_ID not set in .env"
    assert source.fetches == []


def test_week_menu_contains_source_errors() -> None:
    source = _source()
    source.fail(RuntimeError("offline"))

    result = WeekMenu(source).read(REFERENCE)

    assert result.days is None
    assert result.error == "RuntimeError: offline"


def test_week_menu_expires_source_weeks_through_its_interface(tmp_path) -> None:
    db_path = tmp_path / "week-menu.db"
    init_db(db_path)
    now = 10.0
    source = _source()
    week_menu = WeekMenu(source, clock=lambda: now)

    first = week_menu.read(REFERENCE, db_path)
    second = week_menu.read(REFERENCE, db_path)
    now = 911.0
    third = week_menu.read(REFERENCE, db_path)

    assert first.days == second.days == third.days
    assert len(source.fetches) == 2


def test_display_overrides_update_a_cached_week_without_refetching(tmp_path) -> None:
    db_path = tmp_path / "week-menu.db"
    init_db(db_path)
    source = _source()
    week_menu = WeekMenu(source)

    first = week_menu.read(REFERENCE, db_path)
    set_menu_override("CHEESE PIZZA", "Pizza Friday", NOW, db_path)
    overridden = week_menu.read(REFERENCE, db_path)
    clear_menu_override("CHEESE PIZZA", db_path)
    cleared = week_menu.read(REFERENCE, db_path)

    assert first.days is not None
    assert overridden.days is not None
    assert cleared.days is not None
    assert first.days[0].items[0].description == "Cheese Pizza"
    assert overridden.days[0].items[0].description == "Pizza Friday"
    assert cleared.days[0].items[0].description == "Cheese Pizza"
    assert len(source.fetches) == 1


def test_breakfast_read_returns_the_raw_breakfast_menu(tmp_path) -> None:
    db_path = tmp_path / "week-menu.db"
    init_db(db_path)
    set_menu_override("FRENCH TOAST STICKS", "Pancakes", NOW, db_path)

    result = WeekMenu(_source()).read_breakfast(REFERENCE)

    assert result.error is None
    assert result.days == [DayMenu(REFERENCE, [MenuItem("FRENCH TOAST STICKS", "BREAKFAST ENTREE")])]


def test_breakfast_and_lunch_weeks_are_cached_separately(tmp_path) -> None:
    db_path = tmp_path / "week-menu.db"
    init_db(db_path)
    source = _source()
    week_menu = WeekMenu(source)

    lunch = week_menu.read(REFERENCE, db_path)
    breakfast = week_menu.read_breakfast(REFERENCE)
    week_menu.read(REFERENCE, db_path)
    week_menu.read_breakfast(REFERENCE)

    assert lunch.days is not None and breakfast.days is not None
    assert lunch.days[0].items[0].description == "Cheese Pizza"
    assert breakfast.days[0].items[0].description == "FRENCH TOAST STICKS"
    assert len(source.fetches) == 2
    assert set(source.fetches) == {(Meal.LUNCH, REFERENCE), (Meal.BREAKFAST, REFERENCE)}


def test_breakfast_read_reports_an_unconfigured_source_without_fetching() -> None:
    source = _source(config_missing=True)

    result = WeekMenu(source).read_breakfast(REFERENCE)

    assert result.days is None
    assert result.source_config is None
    assert result.error == "SCHOOL_ID not set in .env"
    assert source.fetches == []


def test_breakfast_read_contains_source_errors() -> None:
    source = _source()
    source.fail(RuntimeError("offline"))

    result = WeekMenu(source).read_breakfast(REFERENCE)

    assert result.days is None
    assert result.error == "RuntimeError: offline"
