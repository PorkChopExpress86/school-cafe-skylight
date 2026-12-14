"""Build the planner's production collaborators once, for the server and the command line."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from lunch_planner.menu_catalog.refresh import MenuCatalogRefresh, standard_menu_catalog_refresh
from lunch_planner.publication.skylight_adapter import PyskylightConnection, SkylightConnection
from lunch_planner.school_clock import SchoolClock, SystemSchoolClock
from lunch_planner.school_menu.breakfast import BreakfastSpecials
from lunch_planner.school_menu.source import SchoolCafeMenuSource
from lunch_planner.school_menu.week_menu import WeekMenu


@dataclass(frozen=True)
class ProductionComposition:
    """The production external collaborators the application is built from."""

    skylight: SkylightConnection
    week_menu: WeekMenu
    breakfast_specials: BreakfastSpecials
    school_clock: SchoolClock
    refresh_factory: Callable[[Path], MenuCatalogRefresh]


def compose_production() -> ProductionComposition:
    """Build the one production School Clock, School Menu Source, Week Menu and Breakfast Special, and the refresh."""
    skylight = PyskylightConnection()
    source = SchoolCafeMenuSource()
    week_menu = WeekMenu(source)
    breakfast_specials = BreakfastSpecials(week_menu)
    school_clock = SystemSchoolClock()
    return ProductionComposition(
        skylight=skylight,
        week_menu=week_menu,
        breakfast_specials=breakfast_specials,
        school_clock=school_clock,
        refresh_factory=lambda db_path: standard_menu_catalog_refresh(
            db_path, source, skylight, breakfast_specials, school_clock
        ),
    )
