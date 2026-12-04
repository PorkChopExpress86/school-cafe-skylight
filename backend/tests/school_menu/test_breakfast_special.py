"""Behavior tests for the Breakfast Special interface."""

from __future__ import annotations

from datetime import date

import pytest

from lunch_planner.menu_catalog.persistence import set_menu_override, store_menu_items
from lunch_planner.persistence.schema import init_db
from lunch_planner.school_menu.breakfast import (
    DEFAULT_BREAKFAST_STAPLES,
    FALLBACK_BREAKFAST_SPECIAL,
    BreakfastSpecials,
    NoBreakfast,
    Special,
    Unknown,
)
from lunch_planner.school_menu.models import DayMenu, MenuItem, SchoolCafeConfig
from lunch_planner.school_menu.week_menu import WeekMenu

MONDAY = date(2026, 8, 10)
TUESDAY = date(2026, 8, 11)
SATURDAY = date(2026, 8, 15)


class _Source:
    """In-memory School Menu Source serving one Breakfast Menu week."""

    def __init__(self, week: list[DayMenu] | None = None, error: Exception | None = None) -> None:
        self.week = week or []
        self.error = error
        self.fetches = 0

    def config(self):
        return SchoolCafeConfig("school-1")

    def fetch_week(self, _config, _reference):
        self.fetches += 1
        if self.error is not None:
            raise self.error
        return self.week


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "breakfast.db"
    init_db(path)
    return path


def _store_breakfast(db_path, menu_date: date, *descriptions: str) -> None:
    store_menu_items(
        [(MONDAY, [(menu_date, description, "BREAKFAST ENTREE") for description in descriptions])],
        db_path,
    )


def _breakfast_day(menu_date: date, *descriptions: str) -> DayMenu:
    return DayMenu(
        menu_date,
        [MenuItem("Chocolate Milk", "BREAKFAST MILK")]
        + [MenuItem(description, "BREAKFAST ENTREE") for description in descriptions],
    )


def _read(db_path, *dates: date):
    return BreakfastSpecials(WeekMenu(_Source())).read(dates, db_path)


def test_a_menu_catalog_hit_features_the_hot_entree_over_staples(db_path):
    _store_breakfast(db_path, MONDAY, "Cinnamon Toast Crunch, 1 oz bowl", "COCOA PUFFS", "FRENCH TOAST STICKS")

    assert _read(db_path, MONDAY) == {MONDAY: Special("French Toast Sticks")}


@pytest.mark.parametrize("entree", ["French Toast Sticks", "Breakfast Taco", "Mini Pancakes", "Sausage Biscuit"])
def test_hot_entrees_are_not_mistaken_for_staples(db_path, entree):
    _store_breakfast(db_path, MONDAY, "TRIX", entree)

    assert _read(db_path, MONDAY) == {MONDAY: Special(entree)}


@pytest.mark.parametrize(
    "staples",
    [
        DEFAULT_BREAKFAST_STAPLES,
        tuple(staple.upper() for staple in DEFAULT_BREAKFAST_STAPLES),
        tuple(staple.lower() for staple in DEFAULT_BREAKFAST_STAPLES),
        (
            "CINNAMON TOAST CRUNCH, 1 OZ BOWL",
            "TRIX, Reduced Sugar",
            "Yogurt and Granola",
            "Breakfast Bar, 2 oz cup",
            "Honey Cheerios Cereal",
        ),
    ],
)
def test_a_staples_only_weekday_yields_the_fallback_special(db_path, staples):
    _store_breakfast(db_path, MONDAY, *staples)

    assert _read(db_path, MONDAY) == {MONDAY: Special(FALLBACK_BREAKFAST_SPECIAL)}


def test_a_weekday_without_a_breakfast_menu_has_no_breakfast(db_path):
    assert _read(db_path, MONDAY) == {MONDAY: NoBreakfast()}


def test_a_weekend_has_no_breakfast_even_when_the_catalog_lists_items(db_path):
    _store_breakfast(db_path, SATURDAY, "FRENCH TOAST STICKS")
    source = _Source([_breakfast_day(SATURDAY, "FRENCH TOAST STICKS")])

    result = BreakfastSpecials(WeekMenu(source)).read([SATURDAY], db_path, live_fallback=True)

    assert result == {SATURDAY: NoBreakfast()}
    assert source.fetches == 0


def test_a_display_override_on_the_hot_entree_is_applied_once(db_path):
    _store_breakfast(db_path, MONDAY, "FRENCH TOAST STICKS", "TRIX")
    set_menu_override("FRENCH TOAST STICKS", "Pancakes", db_path)
    set_menu_override("Pancakes", "Waffles", db_path)

    assert _read(db_path, MONDAY) == {MONDAY: Special("Pancakes")}


def test_a_display_override_on_a_staple_does_not_make_it_the_special(db_path):
    _store_breakfast(db_path, MONDAY, "COCOA PUFFS", "TRIX")
    set_menu_override("COCOA PUFFS", "Chocolate Pancakes", db_path)

    assert _read(db_path, MONDAY) == {MONDAY: Special(FALLBACK_BREAKFAST_SPECIAL)}


def test_a_display_override_on_the_fallback_special_is_applied(db_path):
    _store_breakfast(db_path, MONDAY, "COCOA PUFFS", "TRIX")
    set_menu_override(FALLBACK_BREAKFAST_SPECIAL, "Cereal & Yogurt Bar", db_path)

    assert _read(db_path, MONDAY) == {MONDAY: Special("Cereal & Yogurt Bar")}


def test_the_live_fallback_reads_weekdays_the_menu_catalog_lacks(db_path):
    _store_breakfast(db_path, MONDAY, "FRENCH TOAST STICKS")
    source = _Source([_breakfast_day(MONDAY, "OLD PANCAKES"), _breakfast_day(TUESDAY, "TRIX", "BREAKFAST TACO")])

    result = BreakfastSpecials(WeekMenu(source)).read([MONDAY, TUESDAY], db_path, live_fallback=True)

    assert result == {MONDAY: Special("French Toast Sticks"), TUESDAY: Special("Breakfast Taco")}


def test_a_weekday_absent_from_the_live_breakfast_menu_has_no_breakfast(db_path):
    source = _Source([_breakfast_day(MONDAY, "BREAKFAST TACO")])

    result = BreakfastSpecials(WeekMenu(source)).read([TUESDAY], db_path, live_fallback=True)

    assert result == {TUESDAY: NoBreakfast()}


def test_no_live_read_happens_without_the_live_fallback(db_path):
    source = _Source([_breakfast_day(TUESDAY, "BREAKFAST TACO")])

    result = BreakfastSpecials(WeekMenu(source)).read([TUESDAY], db_path)

    assert result == {TUESDAY: NoBreakfast()}
    assert source.fetches == 0


def test_a_live_read_error_is_unknown(db_path):
    source = _Source(error=RuntimeError("HTTP 503"))

    result = BreakfastSpecials(WeekMenu(source)).read([TUESDAY, SATURDAY], db_path, live_fallback=True)

    assert result == {TUESDAY: Unknown("RuntimeError: HTTP 503"), SATURDAY: NoBreakfast()}


def test_a_display_override_on_a_staple_is_excluded_on_the_catalog_and_live_paths_alike(db_path):
    _store_breakfast(db_path, MONDAY, "COCOA PUFFS", "TRIX")
    source = _Source([_breakfast_day(TUESDAY, "COCOA PUFFS", "TRIX")])
    set_menu_override("COCOA PUFFS", "Chocolate Pancakes", db_path)

    result = BreakfastSpecials(WeekMenu(source)).read([MONDAY, TUESDAY], db_path, live_fallback=True)

    assert result == {MONDAY: Special(FALLBACK_BREAKFAST_SPECIAL), TUESDAY: Special(FALLBACK_BREAKFAST_SPECIAL)}


def test_a_display_override_on_a_live_hot_entree_is_applied_once(db_path):
    source = _Source([_breakfast_day(TUESDAY, "FRENCH TOAST STICKS")])
    set_menu_override("FRENCH TOAST STICKS", "Pancakes", db_path)
    set_menu_override("Pancakes", "Waffles", db_path)

    result = BreakfastSpecials(WeekMenu(source)).read([TUESDAY], db_path, live_fallback=True)

    assert result == {TUESDAY: Special("Pancakes")}
