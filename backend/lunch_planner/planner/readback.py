"""Assemble the current, display-resolved Planner Readback."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from lunch_planner.menu_catalog import persistence as menu_catalog_db
from lunch_planner.menu_catalog.display_read import MenuItemDisplayRead
from lunch_planner.planner import persistence as db
from lunch_planner.planner.models import MAKE_AT_HOME
from lunch_planner.school_menu.breakfast import resolve_featured_breakfast_special
from lunch_planner.school_menu.models import get_week_dates
from lunch_planner.school_menu.week_menu import read_week_breakfast, read_week_menu

SelectionPublicationState = Literal["pending", "published", "make_at_home"]
SchoolMenuAvailability = Literal["available", "menu_unavailable", "non_school"]
_SCHOOL_TIME_ZONE = ZoneInfo("America/Chicago")


@dataclass(frozen=True)
class PlannerReadback:
    """Current planner state for requested dates and recent activity."""

    selections: dict[str, dict[int, dict]]
    day_totals: dict[str, int]
    day_sent: dict[str, int]
    history: list[dict]

    @classmethod
    def read(cls, db_path: Path, dates: list[str]) -> PlannerReadback:
        """Read one display-resolved planner state after a completed write or publication."""
        requested_dates = list(dict.fromkeys(dates))
        display = MenuItemDisplayRead.read(db_path, passthrough=(MAKE_AT_HOME,))
        selections, history = db.load_planner_state(db_path, requested_dates)

        _resolve_display_text(selections, history, display)
        _present_selection_publication_state(selections)
        day_totals, day_sent = _compute_day_counts(selections, requested_dates)
        return cls(selections, day_totals, day_sent, history)


def _published_skylight_config() -> dict | None:
    """Load the published Skylight configuration only for the week readback."""
    from lunch_planner.publication.skylight_adapter import published_skylight_config

    return published_skylight_config()


@dataclass(frozen=True)
class WeekPlannerReadback:
    """The complete current weekly planning view for the route caller."""

    week: list[dict[str, Any]]
    kids: list[dict]
    planner: PlannerReadback
    ref: str
    prev_week: str
    next_week: str
    today: str
    school_cfg: Any
    skylight_cfg: dict | None
    menu_error: str | None

    @classmethod
    def read(cls, db_path: Path, ref: date) -> WeekPlannerReadback:
        """Read the displayed Menu and all planner state for one school week."""
        menu = read_week_menu(ref, db_path)
        dates = [menu_date.isoformat() for menu_date in get_week_dates(ref)]
        planner = PlannerReadback.read(db_path, dates)
        kids = db.load_kids(db_path)
        display = MenuItemDisplayRead.read(db_path)

        db_breakfast = menu_catalog_db.fetch_breakfast_items_for_dates(dates, db_path)
        missing_dates = [d for d in dates if not db_breakfast.get(d)]
        b_by_date: dict[str, list[str]] = {}
        if missing_dates:
            try:
                b_menu = read_week_breakfast(ref, db_path)
                b_by_date = {
                    day.date.isoformat(): [item.description for item in day.entrees]
                    for day in (b_menu.days or [])
                }
            except Exception:  # noqa: BLE001
                b_by_date = {}

        daily_breakfast = {
            d: resolve_featured_breakfast_special(db_breakfast.get(d) or b_by_date.get(d, []), display=display)
            for d in dates
        }

        return cls(
            week=[
                {
                    "date": day.date.isoformat(),
                    "weekday": day.date.strftime("%A"),
                    "entrees": [entree.description for entree in day.entrees],
                    "breakfast": daily_breakfast.get(day.date.isoformat()),
                }
                for day in (menu.days or [])
            ],
            kids=kids,
            planner=planner,
            ref=ref.isoformat(),
            prev_week=(ref - timedelta(days=7)).isoformat(),
            next_week=(ref + timedelta(days=7)).isoformat(),
            today=date.today().isoformat(),
            school_cfg=menu.source_config,
            skylight_cfg=_published_skylight_config(),
            menu_error=menu.error,
        )

    def as_payload(self) -> dict:
        """Return the established Week Planner response shape."""
        return {
            "week": self.week,
            "kids": self.kids,
            "selections": self.planner.selections,
            "day_totals": self.planner.day_totals,
            "day_sent": self.planner.day_sent,
            "history": self.planner.history,
            "ref": self.ref,
            "prev_week": self.prev_week,
            "next_week": self.next_week,
            "today": self.today,
            "school_cfg": self.school_cfg,
            "skylight_cfg": self.skylight_cfg,
            "menu_error": self.menu_error,
        }


@dataclass(frozen=True)
class MonthPlannerReadback:
    """The current read-only monthly Selection summary."""

    month: str
    kids: list[dict]
    planner: PlannerReadback
    today: str
    prev_month: str
    next_month: str
    current_month: str
    availability: dict[str, SchoolMenuAvailability]
    menu_catalog_freshness: str | None
    breakfast_specials: dict[str, str | None]

    @classmethod
    def read(
        cls, db_path: Path, requested_month: str | None = None, current_date: date | None = None
    ) -> MonthPlannerReadback:
        """Read one normalized School Date month without requesting any remote menu data."""
        current_date = current_date or _school_today()
        reference_month = _month_reference(requested_month, current_date)
        month_dates = _month_dates(reference_month)
        known_menu_dates = menu_catalog_db.fetch_menu_dates(month_dates[0], month_dates[-1], db_path)
        display = MenuItemDisplayRead.read(db_path)
        db_breakfast = menu_catalog_db.fetch_breakfast_items_for_dates(month_dates, db_path)
        breakfast_specials = {
            menu_date: (
                None
                if date.fromisoformat(menu_date).weekday() >= 5
                else resolve_featured_breakfast_special(db_breakfast.get(menu_date, []), display=display)
            )
            for menu_date in month_dates
        }
        return cls(
            month=reference_month.strftime("%Y-%m"),
            kids=db.load_kids(db_path),
            planner=PlannerReadback.read(db_path, month_dates),
            today=current_date.isoformat(),
            prev_month=_shift_month(reference_month, -1).strftime("%Y-%m"),
            next_month=_shift_month(reference_month, 1).strftime("%Y-%m"),
            current_month=current_date.strftime("%Y-%m"),
            availability=_menu_availability(month_dates, known_menu_dates),
            menu_catalog_freshness=menu_catalog_db.fetch_last_successful_sync(db_path),
            breakfast_specials=breakfast_specials,
        )

    def as_payload(self) -> dict:
        """Return the Month Planner Readback response shape."""
        return {
            "month": self.month,
            "today": self.today,
            "kids": self.kids,
            "selections": self.planner.selections,
            "day_totals": self.planner.day_totals,
            "day_sent": self.planner.day_sent,
            "prev_month": self.prev_month,
            "next_month": self.next_month,
            "current_month": self.current_month,
            "availability": self.availability,
            "menu_catalog_freshness": self.menu_catalog_freshness,
            "breakfast_specials": self.breakfast_specials,
        }


def _school_today() -> date:
    return datetime.now(_SCHOOL_TIME_ZONE).date()


def _month_reference(requested_month: str | None, current_date: date) -> date:
    if requested_month and re.fullmatch(r"\d{4}-\d{2}", requested_month):
        try:
            return date.fromisoformat(f"{requested_month}-01")
        except ValueError:
            pass
    return current_date.replace(day=1)


def _shift_month(reference_month: date, offset: int) -> date:
    month_index = reference_month.year * 12 + reference_month.month - 1 + offset
    return date(month_index // 12, month_index % 12 + 1, 1)


def _menu_availability(
    dates: list[str], known_menu_dates: set[str]
) -> dict[str, SchoolMenuAvailability]:
    availability: dict[str, SchoolMenuAvailability] = {}
    for menu_date in dates:
        if date.fromisoformat(menu_date).weekday() >= 5:
            availability[menu_date] = "non_school"
        elif menu_date in known_menu_dates:
            availability[menu_date] = "available"
        else:
            availability[menu_date] = "menu_unavailable"
    return availability


def _month_dates(current_date: date) -> list[str]:
    first_day = current_date.replace(day=1)
    if first_day.month == 12:
        next_month = first_day.replace(year=first_day.year + 1, month=1)
    else:
        next_month = first_day.replace(month=first_day.month + 1)
    days_in_month = (next_month - first_day).days
    return [(first_day + timedelta(days=offset)).isoformat() for offset in range(days_in_month)]


def _resolve_display_text(
    selections: dict[str, dict[int, dict]], history: list[dict], display: MenuItemDisplayRead
) -> None:
    for kid_map in selections.values():
        for state in kid_map.values():
            if state.get("selection"):
                state["selection"] = display.display(state["selection"])
    for entry in history:
        if entry.get("selection"):
            entry["selection"] = display.display(entry["selection"])


def _compute_day_counts(
    selections: dict[str, dict[int, dict]], dates: list[str]
) -> tuple[dict[str, int], dict[str, int]]:
    totals: dict[str, int] = {}
    sent: dict[str, int] = {}
    for menu_date in dates:
        day = selections.get(menu_date, {})
        totals[menu_date] = len(day)
        sent[menu_date] = sum(1 for selection in day.values() if selection["publication_state"] == "published")
    return totals, sent


def _present_selection_publication_state(selections: dict[str, dict[int, dict]]) -> None:
    for kid_map in selections.values():
        for state in kid_map.values():
            state["publication_state"] = _selection_publication_state(
                state["selection"],
                state["sent_at"],
                state["sent_sitting_id"],
            )


def _selection_publication_state(
    selection: str,
    sent_at: str | None,
    sent_sitting_id: str | None,
) -> SelectionPublicationState:
    if sent_sitting_id:
        return "published"
    if sent_at and selection == MAKE_AT_HOME:
        return "make_at_home"
    return "pending"
