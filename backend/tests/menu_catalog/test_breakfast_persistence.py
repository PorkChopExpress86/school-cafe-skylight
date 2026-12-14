"""Tests for breakfast menu items persistence."""

from __future__ import annotations

from datetime import date

from school_time import NOW

from lunch_planner.menu_catalog.persistence import (
    fetch_breakfast_items_for_dates,
    store_menu_items,
)
from lunch_planner.persistence.schema import init_db


def test_fetch_breakfast_items_for_dates_filters_to_breakfast_category(tmp_path):
    db_path = tmp_path / "test-breakfast.db"
    init_db(db_path)

    d1 = date(2026, 8, 17)
    d2 = date(2026, 8, 18)
    week_start = date(2026, 8, 17)

    items = [
        (d1, "FRENCH TOAST STICKS", "BREAKFAST ENTREE"),
        (d1, "CINNAMON TOAST CRUNCH", "BREAKFAST ENTREE"),
        (d1, "CHEESE PIZZA", "LUNCH ENTREE"),
        (d2, "YOGURT & GRANOLA", "BREAKFAST ENTREE"),
        (d2, "BURGER", "LUNCH ENTREE"),
    ]
    store_menu_items([(week_start, items)], NOW, db_path)

    result = fetch_breakfast_items_for_dates(["2026-08-17", "2026-08-18", "2026-08-19"], db_path)

    assert result == {
        "2026-08-17": ["CINNAMON TOAST CRUNCH", "FRENCH TOAST STICKS"],
        "2026-08-18": ["YOGURT & GRANOLA"],
        "2026-08-19": [],
    }
