"""Production entry point for the School Lunch Planner application."""

from __future__ import annotations

import logging
import os
from contextlib import contextmanager
from pathlib import Path

from lunch_planner.application import create_app
from lunch_planner.composition import compose_production
from lunch_planner.persistence.connection import DEFAULT_DB_PATH
from lunch_planner.persistence.connection import get_db as open_database
from lunch_planner.persistence.schema import init_db as initialize_database

BACKEND_DIR = Path(__file__).resolve().parent.parent
DB_PATH = DEFAULT_DB_PATH
logger = logging.getLogger(__name__)


@contextmanager
def get_db():
    """Open the configured SQLite database for legacy operational callers."""
    with open_database(DB_PATH) as connection:
        yield connection


def init_db() -> None:
    """Initialize the configured SQLite database."""
    initialize_database(DB_PATH)


production = compose_production()
app = create_app(
    lambda: DB_PATH,
    skylight=production.skylight,
    week_menu=production.week_menu,
    breakfast_specials=production.breakfast_specials,
    school_clock=production.school_clock,
    refresh_factory=production.refresh_factory,
    report_failure=logger.warning,
    static_dir=BACKEND_DIR / "static",
    # Host names the planner is opened by; set ALLOWED_HOSTS to add the tailnet IP or name.
    allowed_hosts=[h.strip() for h in os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()],
)
