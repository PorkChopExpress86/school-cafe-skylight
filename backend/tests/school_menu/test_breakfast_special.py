"""Tests for featured breakfast special resolution."""

from __future__ import annotations

from lunch_planner.menu_catalog.display import MenuItemDisplay
from lunch_planner.school_menu.breakfast import (
    DEFAULT_BREAKFAST_STAPLES,
    FALLBACK_BREAKFAST_SPECIAL,
    is_breakfast_staple,
    resolve_featured_breakfast_special,
)


def test_is_breakfast_staple_identifies_all_default_staples_case_insensitively():
    for staple in DEFAULT_BREAKFAST_STAPLES:
        assert is_breakfast_staple(staple)
        assert is_breakfast_staple(staple.upper())
        assert is_breakfast_staple(staple.lower())


def test_is_breakfast_staple_normalizes_packaging_and_variations():
    assert is_breakfast_staple("CINNAMON TOAST CRUNCH, 1 OZ BOWL")
    assert is_breakfast_staple("TRIX, Reduced Sugar")
    assert is_breakfast_staple("Yogurt and Granola")
    assert is_breakfast_staple("Breakfast Bar, 2 oz cup")
    assert is_breakfast_staple("Honey Cheerios Cereal")

    # Hot entrees are not staples
    assert not is_breakfast_staple("French Toast Sticks")
    assert not is_breakfast_staple("Breakfast Taco")
    assert not is_breakfast_staple("Mini Pancakes")
    assert not is_breakfast_staple("Sausage Biscuit")


def test_resolve_featured_breakfast_special_returns_hot_entree():
    items = [
        "Cinnamon Toast Crunch, 1 oz bowl",
        "Cocoa Puffs",
        "FRENCH TOAST STICKS",
        "Yogurt & Granola",
    ]
    assert resolve_featured_breakfast_special(items) == "French Toast Sticks"


def test_resolve_featured_breakfast_special_falls_back_when_only_staples():
    items = [
        "Cinnamon Toast Crunch",
        "Cocoa Puffs",
        "Breakfast Bar",
        "TRIX",
    ]
    assert resolve_featured_breakfast_special(items) == FALLBACK_BREAKFAST_SPECIAL


def test_resolve_featured_breakfast_special_returns_none_for_empty_items():
    assert resolve_featured_breakfast_special([]) is None
    assert resolve_featured_breakfast_special(None) is None


def test_resolve_featured_breakfast_special_applies_menu_item_display_overrides():
    display = MenuItemDisplay(
        {
            "French Toast Sticks": "French Toast Sticks w/ Maple Syrup",
            FALLBACK_BREAKFAST_SPECIAL: "Cereal & Yogurt Bar",
        }
    )

    items_with_hot = ["French Toast Sticks", "Cocoa Puffs"]
    assert resolve_featured_breakfast_special(items_with_hot, display=display) == "French Toast Sticks w/ Maple Syrup"

    items_only_staples = ["Cocoa Puffs", "Trix"]
    assert resolve_featured_breakfast_special(items_only_staples, display=display) == "Cereal & Yogurt Bar"
