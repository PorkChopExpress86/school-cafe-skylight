"""Meal-plan Publication HTTP routes and request validation."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date as date_cls
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from lunch_planner.publication.breakfast_publisher import BreakfastPublisher
from lunch_planner.publication.control import PublicationControl
from lunch_planner.publication.skylight_adapter import SkylightConnection
from lunch_planner.school_clock import SchoolClock
from lunch_planner.school_menu.breakfast import BreakfastSpecials
from lunch_planner.school_menu.models import get_week_dates


class SendDayRequest(BaseModel):
    """One requested date for Meal-plan Publication."""

    menu_date: str


class SendWeekRequest(BaseModel):
    """Any reference date within the requested school week."""

    date: str


def create_router(
    database_path: Callable[[], Path],
    *,
    skylight: SkylightConnection,
    breakfast_specials: BreakfastSpecials,
    school_clock: SchoolClock,
) -> APIRouter:
    """Create the Meal-plan Publication router over the application's Skylight Connection and Breakfast Special."""
    router = APIRouter(prefix="/api")

    def _control() -> PublicationControl:
        db_path = database_path()
        breakfast = BreakfastPublisher(db_path, skylight, breakfast_specials, live_fallback=True)
        return PublicationControl(db_path, skylight, breakfast)

    @router.post("/send-day")
    def publish_day(request: SendDayRequest) -> dict:
        _parse_menu_date(request.menu_date)
        control = _control()
        return control.publish([date_cls.fromisoformat(request.menu_date)]).as_day_payload()

    @router.post("/send-week")
    def publish_week(request: SendWeekRequest) -> dict:
        reference = _parse_week_reference(request.date, school_clock)
        control = _control()
        return control.publish(get_week_dates(reference)).as_week_payload()

    return router


def _parse_menu_date(value: str) -> date_cls:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid menu_date {value!r}; expected YYYY-MM-DD.")


def _parse_week_reference(value: str, school_clock: SchoolClock) -> date_cls:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return school_clock.today()
