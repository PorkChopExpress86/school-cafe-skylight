"""Read the Breakfast Special for School Dates.

Elementary school breakfast menus offer standard daily staples alongside one
rotating hot special. This module isolates the hot special, applies Display
Text once, and provides a fallback when only staples are offered.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from lunch_planner.menu_catalog.display import cased_menu_item, clean_menu_description
from lunch_planner.menu_catalog.display_read import MenuItemDisplayRead
from lunch_planner.menu_catalog.persistence import fetch_breakfast_items_for_dates
from lunch_planner.school_menu.models import get_week_dates
from lunch_planner.school_menu.week_menu import WeekMenu, _default_week_menu

if TYPE_CHECKING:
    from lunch_planner.menu_catalog.display import MenuItemDisplay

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


def _is_breakfast_staple(text: str, staples: Iterable[str] = DEFAULT_BREAKFAST_STAPLES) -> bool:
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
            for cleaned in (clean_menu_description(item) for item in item_list)
            if cleaned and not _is_breakfast_staple(cleaned, staples=staples)
        ),
        fallback,
    )
    display_fn = display.display if display is not None else cased_menu_item
    return display_fn(special)


@dataclass(frozen=True)
class Special:
    """The Display Text-resolved Breakfast Special, or the fallback when only staples are served."""

    text: str


@dataclass(frozen=True)
class NoBreakfast:
    """A weekend, or a weekday with no Breakfast Menu."""


@dataclass(frozen=True)
class Unknown:
    """The Breakfast Menu could not be read."""

    error: str


BreakfastSpecialResult = Special | NoBreakfast | Unknown


class BreakfastSpecials:
    """Own the one rule for the Breakfast Special of a School Date."""

    def __init__(self, week_menu: WeekMenu) -> None:
        self._week_menu = week_menu

    def read(
        self, dates: Iterable[date], db_path: Path | None = None, *, live_fallback: bool = False
    ) -> dict[date, BreakfastSpecialResult]:
        """Return each School Date's Breakfast Special, reading the live Breakfast Menu only when asked."""
        requested = list(dict.fromkeys(dates))
        school_dates = [school_date for school_date in requested if school_date.weekday() < 5]
        catalog = fetch_breakfast_items_for_dates([school_date.isoformat() for school_date in school_dates], db_path)
        missing = [school_date for school_date in school_dates if not catalog.get(school_date.isoformat())]
        live = self._read_live(missing) if live_fallback else {}
        display = MenuItemDisplayRead.read(db_path)
        results: dict[date, BreakfastSpecialResult] = dict.fromkeys(requested, NoBreakfast())
        for school_date in school_dates:
            items = catalog.get(school_date.isoformat()) or live.get(school_date)
            if isinstance(items, Unknown):
                results[school_date] = items
                continue
            special = resolve_featured_breakfast_special(items, display=display)
            if special is not None:
                results[school_date] = Special(special)
        return results

    def _read_live(self, school_dates: list[date]) -> dict[date, list[str] | Unknown]:
        live: dict[date, list[str] | Unknown] = {}
        for school_date in school_dates:
            if school_date in live:
                continue
            week = self._week_menu.read_breakfast(school_date)
            week_dates = get_week_dates(school_date)
            if week.error is not None:
                live.update(dict.fromkeys(week_dates, Unknown(week.error)))
                continue
            live.update(dict.fromkeys(week_dates, []))
            live.update({day.date: [item.description for item in day.entrees] for day in week.days or ()})
        return live


_default_breakfast_specials = BreakfastSpecials(_default_week_menu)


def read_breakfast_specials(
    dates: Iterable[date], db_path: Path | None = None, *, live_fallback: bool = False
) -> dict[date, BreakfastSpecialResult]:
    """Read through the process-wide Breakfast Special module."""
    return _default_breakfast_specials.read(dates, db_path, live_fallback=live_fallback)
