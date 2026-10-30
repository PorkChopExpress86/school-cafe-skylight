"""Featured school breakfast special resolution and staples filtering.

Elementary school breakfast menus offer standard daily staples alongside one
rotating hot special. This module isolates the hot special, applies display
overrides, and provides a fallback when only staples are offered.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import TYPE_CHECKING

from lunch_planner.menu_catalog.display import cased_menu_item, clean_menu_description

if TYPE_CHECKING:
    from lunch_planner.menu_catalog.display import MenuItemDisplay
    from lunch_planner.menu_catalog.display_read import MenuItemDisplayRead

DEFAULT_BREAKFAST_STAPLES: tuple[str, ...] = (
    "Breakfast Bar",
    "Yogurt & Granola",
    "Cinnamon Toast Crunch",
    "Cocoa Puffs",
    "Honey Cheerios",
    "TRIX",
)

FALLBACK_BREAKFAST_SPECIAL: str = "Assorted Cereal & Yogurt"


def _normalize_staple_text(text: str) -> str:
    """Normalize text for staple comparison by stripping portion noise and punctuation."""
    cleaned = clean_menu_description(text).lower()
    cleaned = cleaned.replace("&", " and ")
    cleaned = re.sub(r"[^a-z0-9\s]", "", cleaned)
    return " ".join(cleaned.split())


def is_breakfast_staple(text: str, staples: Iterable[str] = DEFAULT_BREAKFAST_STAPLES) -> bool:
    """Check whether a menu item description matches a known breakfast staple.

    Args:
        text: The raw or cleaned menu description.
        staples: The collection of staple item names to compare against.

    Returns:
        True if the item is recognized as a staple, False otherwise.
    """
    if not text:
        return False
    norm_text = _normalize_staple_text(text)
    for staple in staples:
        norm_staple = _normalize_staple_text(staple)
        if norm_text == norm_staple or norm_staple in norm_text:
            return True
    return False


def resolve_featured_breakfast_special(
    items: Iterable[str] | None,
    display: MenuItemDisplay | MenuItemDisplayRead | None = None,
    staples: Iterable[str] = DEFAULT_BREAKFAST_STAPLES,
    fallback: str = FALLBACK_BREAKFAST_SPECIAL,
) -> str | None:
    """Resolve the day's featured breakfast special from entree descriptions.

    Daily staples are excluded from consideration. The first unique hot entree
    is resolved as the day's special with display overrides applied. If only
    staples are served, a fallback special is returned. If no items are served
    (e.g., non-school days or student holidays), None is returned.

    Args:
        items: An iterable of breakfast entree descriptions, or None.
        display: Optional display resolver (MenuItemDisplay or MenuItemDisplayRead).
        staples: Collection of staples to filter out.
        fallback: Fallback label when only staples are served.

    Returns:
        The resolved breakfast special string, or None if no items were provided.
    """
    if items is None:
        return None

    item_list = [item for item in items if item and item.strip()]
    if not item_list:
        return None

    non_staples: list[str] = []
    seen: set[str] = set()

    for item in item_list:
        cleaned = clean_menu_description(item).strip()
        if not cleaned:
            continue
        if is_breakfast_staple(cleaned, staples=staples):
            continue
        cased = cased_menu_item(cleaned)
        if cased not in seen:
            seen.add(cased)
            non_staples.append(cleaned)

    display_fn = display.display if display is not None else cased_menu_item

    if non_staples:
        return display_fn(non_staples[0])

    return display_fn(fallback)
