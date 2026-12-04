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
)
from lunch_planner.school_menu.week_menu import WeekMenu

MONDAY = date(2026, 8, 10)
SATURDAY = date(2026, 8, 15)


class _Source:
    def __init__(self) -> None:
        self.fetches = 0

    def config(self):
        raise AssertionError("the Menu Catalog read must not reach the School Menu Source")

    def fetch_week(self, _config, _reference):
        self.fetches += 1
        raise AssertionError("the Menu Catalog read must not reach the School Menu Source")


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
    source = _Source()

    result = BreakfastSpecials(WeekMenu(source)).read([SATURDAY], db_path)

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
