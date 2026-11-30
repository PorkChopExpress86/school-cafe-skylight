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
    """Check whether a menu item description matches a known breakfast staple."""
    if not text:
        return False
    norm_text = _normalize_staple_text(text)
    return any(_normalize_staple_text(staple) in norm_text for staple in staples)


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
    """
    item_list = [item for item in items or () if item and item.strip()]
    if not item_list:
        return None

    special = next(
        (
            cleaned
            for cleaned in (clean_menu_description(item).strip() for item in item_list)
            if cleaned and not is_breakfast_staple(cleaned, staples=staples)
        ),
        fallback,
    )
    display_fn = display.display if display is not None else cased_menu_item
    return display_fn(special)
