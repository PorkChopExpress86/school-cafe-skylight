"""Build the planner's production collaborators once, for the server and the command line."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from lunch_planner.menu_catalog.refresh import MenuCatalogRefresh, standard_menu_catalog_refresh
from lunch_planner.publication.skylight_adapter import PyskylightConnection, SkylightConnection
from lunch_planner.school_menu.source import SchoolCafeMenuSource


@dataclass(frozen=True)
class ProductionComposition:
    """The production external collaborators the application is built from."""

    skylight: SkylightConnection
    refresh_factory: Callable[[Path], MenuCatalogRefresh]


def compose_production() -> ProductionComposition:
    """Build the production Skylight Connection and School Menu Source, and the refresh over them."""
    skylight = PyskylightConnection()
    source = SchoolCafeMenuSource()
    return ProductionComposition(
        skylight=skylight,
        refresh_factory=lambda db_path: standard_menu_catalog_refresh(db_path, source, skylight),
    )
