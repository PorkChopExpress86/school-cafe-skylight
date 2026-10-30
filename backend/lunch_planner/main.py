"""Production entry point for the School Lunch Planner application."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from lunch_planner.application import create_app
from lunch_planner.menu_catalog.refresh import MenuCatalogRefresh, default_menu_catalog_refresh
from lunch_planner.persistence.connection import DEFAULT_DB_PATH
from lunch_planner.persistence.connection import get_db as open_database
from lunch_planner.persistence.schema import init_db as initialize_database
from lunch_planner.publication.breakfast_publisher import BreakfastPublisher
from lunch_planner.publication.skylight_adapter import default_skylight_adapter, skylight_frame_id, skylight_login

BACKEND_DIR = Path(__file__).resolve().parent.parent
DB_PATH = DEFAULT_DB_PATH


@contextmanager
def get_db():
    """Open the configured SQLite database for legacy operational callers."""
    with open_database(DB_PATH) as connection:
        yield connection


def init_db() -> None:
    """Initialize the configured SQLite database."""
    initialize_database(DB_PATH)


def _skylight_login():
    """Open a production Skylight client through the narrow adapter seam."""
    return skylight_login()


logger = logging.getLogger(__name__)


def _skylight_adapter_factory():
    adapter = default_skylight_adapter()
    if adapter is None:
        raise RuntimeError("Skylight credentials not configured")
    return adapter


def _publish_breakfast(db_path: Path, dates: Sequence[date]) -> None:
    try:
        BreakfastPublisher(db_path, _skylight_adapter_factory).publish(dates)
    except Exception:  # noqa: BLE001
        logger.warning("Failed to publish breakfast during catalog refresh", exc_info=True)


def _default_refresh_factory(database_path: Path) -> MenuCatalogRefresh:
    try:
        return default_menu_catalog_refresh(
            database_path,
            on_refresh=lambda dates: _publish_breakfast(database_path, dates),
        )
    except TypeError:
        return default_menu_catalog_refresh(database_path)


app = create_app(
    lambda: DB_PATH,
    publication_frame_id=lambda: skylight_frame_id(),
    publication_login=lambda: _skylight_login(),
    report_failure=logging.getLogger(__name__).warning,
    refresh_factory=_default_refresh_factory,
    static_dir=BACKEND_DIR / "static",
)
