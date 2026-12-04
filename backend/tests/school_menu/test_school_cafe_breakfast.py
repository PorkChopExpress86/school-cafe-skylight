"""Tests for SchoolCafe breakfast menu retrieval, category filtering, and normalization."""

from __future__ import annotations

from datetime import date

from lunch_planner.school_menu.models import Meal, MenuItem, SchoolCafeConfig
from lunch_planner.school_menu.school_cafe_adapter import extract_items, get_weekly_items


def test_extract_breakfast_items_list_format_filters_sides_and_normalizes() -> None:
    entries = [
        {"MenuItemDescription": "CINNAMON TOAST CRUNCH, 2 OZ CUP", "Category": "BREAKFAST ENTREE"},
        {"MenuItemDescription": "FRENCH TOAST STICKS", "Category": "BREAKFAST ENTREE"},
        {"MenuItemDescription": "1% WHITE MILK, 8 OZ", "Category": "BREAKFAST MILK"},
        {"MenuItemDescription": "FRESH APPLE", "Category": "BREAKFAST FRUIT"},
        {"MenuItemDescription": "ORANGE JUICE, 4 OZ", "Category": "BREAKFAST JUICE"},
    ]

    items = extract_items(entries)

    assert items == [
        MenuItem(description="CINNAMON TOAST CRUNCH", category="BREAKFAST ENTREE"),
        MenuItem(description="FRENCH TOAST STICKS", category="BREAKFAST ENTREE"),
    ]


def test_extract_breakfast_items_dict_format_filters_sides_and_normalizes() -> None:
    entries = {
        "BREAKFAST ENTREE": [
            {"MenuItemDescription": "MINI PANCAKES, 3.1 OZ"},
            {"MenuItemDescription": "YOGURT, CUP 4.5 OZ"},
        ],
        "BREAKFAST MILK": [
            {"MenuItemDescription": "CHOCOLATE MILK, 8 OZ"},
        ],
        "BREAKFAST FRUIT": [
            {"MenuItemDescription": "CHILLED PEACHES"},
        ],
    }

    items = extract_items(entries)

    assert items == [
        MenuItem(description="MINI PANCAKES", category="BREAKFAST ENTREE"),
        MenuItem(description="YOGURT", category="BREAKFAST ENTREE"),
    ]


def test_extract_breakfast_items_excludes_all_non_entree_breakfast_categories() -> None:
    entries = [
        {"MenuItemDescription": "BREAKFAST BURRITO", "Category": "BREAKFAST ENTREE"},
        {"MenuItemDescription": "APPLE SLICES", "Category": "Breakfast Fruit"},
        {"MenuItemDescription": "1% CHOCOLATE MILK", "Category": "Breakfast Milk"},
        {"MenuItemDescription": "ORANGE JUICE", "Category": "Breakfast Juice"},
        {"MenuItemDescription": "HASH BROWNS", "Category": "Breakfast Sides"},
        {"MenuItemDescription": "SYRUP CUP", "Category": "Breakfast Condiments"},
    ]
    items = extract_items(entries)
    assert items == [MenuItem(description="BREAKFAST BURRITO", category="BREAKFAST ENTREE")]



def test_get_weekly_items_retrieves_breakfast_entrees_for_entire_week(monkeypatch) -> None:
    monday_payload = {
        "8/24/2026": [
            {"MenuItemDescription": "FRENCH TOAST STICKS", "Category": "BREAKFAST ENTREE"},
            {"MenuItemDescription": "1% WHITE MILK", "Category": "BREAKFAST MILK"},
        ],
        "8/25/2026": [
            {"MenuItemDescription": "APPLE JACKS, REDUCED SUGAR", "Category": "BREAKFAST ENTREE"},
            {"MenuItemDescription": "APPLE JUICE", "Category": "BREAKFAST JUICE"},
        ],
        "8/26/2026": [],
        "8/27/2026": [
            {"MenuItemDescription": "BREAKFAST TACO", "Category": "BREAKFAST ENTREE"},
        ],
        "8/28/2026": [
            {"MenuItemDescription": "CUP 4.5 OZ YOGURT", "Category": "BREAKFAST ENTREE"},
        ],
    }

    config = SchoolCafeConfig("school-1")
    monkeypatch.setattr(
        "lunch_planner.school_menu.school_cafe_adapter.fetch_weekly_menu",
        lambda _config, _meal, _date: monday_payload,
    )

    days = get_weekly_items(config, Meal.BREAKFAST, date(2026, 8, 24))

    assert len(days) == 5
    assert days[0].date == date(2026, 8, 24)
    assert days[0].items == [MenuItem("FRENCH TOAST STICKS", "BREAKFAST ENTREE")]
    assert days[0].entrees == [MenuItem("FRENCH TOAST STICKS", "BREAKFAST ENTREE")]

    assert days[1].date == date(2026, 8, 25)
    assert days[1].items == [MenuItem("APPLE JACKS", "BREAKFAST ENTREE")]

    assert days[2].date == date(2026, 8, 26)
    assert days[2].items == []

    assert days[3].date == date(2026, 8, 27)
    assert days[3].items == [MenuItem("BREAKFAST TACO", "BREAKFAST ENTREE")]

    assert days[4].date == date(2026, 8, 28)
    assert days[4].items == [MenuItem("YOGURT", "BREAKFAST ENTREE")]
