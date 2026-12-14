"""Planner HTTP routes and request validation."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date as date_cls
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from lunch_planner.planner.readback import MonthPlannerReadback, WeekPlannerReadback
from lunch_planner.planner.selection_change import SelectionChange, UnknownKidError
from lunch_planner.school_clock import parse_school_date

if TYPE_CHECKING:
    from lunch_planner.publication.skylight_adapter import SkylightConnection
    from lunch_planner.school_clock import SchoolClock
    from lunch_planner.school_menu.breakfast import BreakfastSpecials
    from lunch_planner.school_menu.week_menu import WeekMenu

MAX_SELECTION_LEN = 200


class SelectRequest(BaseModel):
    """One Planner Selection Change request."""

    kid_id: int
    menu_date: str
    selection: str


def create_router(
    database_path: Callable[[], Path],
    *,
    skylight: SkylightConnection,
    week_menu: WeekMenu,
    breakfast_specials: BreakfastSpecials,
    school_clock: SchoolClock,
) -> APIRouter:
    """Create the Planner router with its application-provided SQLite path, Skylight Connection and menus."""
    router = APIRouter(prefix="/api")

    @router.get("/week")
    def read_week(date: Annotated[str | None, Query()] = None) -> dict:
        ref = _parse_week_reference(date, school_clock)
        return WeekPlannerReadback.read(
            database_path(), ref, skylight.published(), week_menu, breakfast_specials, school_clock
        ).as_payload()

    @router.get("/month")
    def read_month(month: Annotated[str | None, Query()] = None) -> dict:
        return MonthPlannerReadback.read(database_path(), breakfast_specials, school_clock, month).as_payload()

    @router.post("/select")
    def apply_selection(request: SelectRequest) -> dict:
        _parse_menu_date(request.menu_date)
        selection = _sanitize_selection(request.selection)
        try:
            result = SelectionChange(database_path(), school_clock).apply(request.kid_id, request.menu_date, selection)
        except UnknownKidError:
            raise HTTPException(status_code=404, detail=f"Unknown kid_id {request.kid_id}.")
        return {
            "kid_id": result.kid_id,
            "menu_date": result.menu_date,
            "selection": result.selection,
            "sent_at": result.sent_at,
            "day_totals": result.readback.day_totals,
            "day_sent": result.readback.day_sent,
            "history": result.readback.history,
        }

    return router


def _parse_week_reference(value: str | None, school_clock: SchoolClock) -> date_cls:
    if value:
        try:
            return parse_school_date(value)
        except ValueError:
            pass
    return school_clock.today()


def _parse_menu_date(value: str) -> date_cls:
    try:
        return parse_school_date(value)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid menu_date {value!r}; expected YYYY-MM-DD.")


def _sanitize_selection(selection: str) -> str:
    selection = selection.strip()
    if not selection:
        raise HTTPException(status_code=400, detail="selection must not be empty.")
    if len(selection) > MAX_SELECTION_LEN:
        raise HTTPException(status_code=400, detail=f"selection too long (max {MAX_SELECTION_LEN} characters).")
    if any(ord(character) < 0x20 for character in selection):
        raise HTTPException(status_code=400, detail="selection contains control characters.")
    return selection
