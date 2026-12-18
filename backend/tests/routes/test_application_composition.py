"""Behavior tests for application composition around feature routers."""

from __future__ import annotations

import asyncio
from pathlib import Path
from threading import Event

import pytest
from conftest import InMemorySchoolMenuSource
from fastapi.testclient import TestClient
from in_memory_skylight import InMemorySkylightConnection

from lunch_planner.application import create_app
from lunch_planner.persistence.connection import get_db
from lunch_planner.school_clock import SystemSchoolClock
from lunch_planner.school_menu.breakfast import BreakfastSpecials
from lunch_planner.school_menu.week_menu import WeekMenu


class _Refresh:
    def __init__(self) -> None:
        self.started = Event()

    async def run_schedule(self, _report_failure) -> None:
        self.started.set()
        await asyncio.Event().wait()


def test_application_starts_refresh_and_serves_health_before_spa_fallback(tmp_path: Path) -> None:
    database_path = tmp_path / "app.db"
    static_dir = tmp_path / "static"
    (static_dir / "assets").mkdir(parents=True)
    (static_dir / "index.html").write_text("Lunch Planner", encoding="utf-8")
    refresh = _Refresh()
    week_menu = WeekMenu(InMemorySchoolMenuSource())
    app = create_app(
        lambda: database_path,
        skylight=InMemorySkylightConnection(),
        week_menu=week_menu,
        breakfast_specials=BreakfastSpecials(week_menu),
        school_clock=SystemSchoolClock(),
        report_failure=lambda _message: None,
        refresh_factory=lambda _database_path: refresh,
        static_dir=static_dir,
        allowed_hosts=["testserver"],
    )

    with TestClient(app) as client:
        assert refresh.started.wait(timeout=1)
        with get_db(database_path) as connection:
            assert connection.execute("SELECT COUNT(*) FROM kids").fetchone()[0] == 2
        assert client.get("/api/health").json() == {"status": "ok"}
        spa_response = client.get("/planner")
        assert spa_response.text == "Lunch Planner"
        assert spa_response.headers["cache-control"] == "no-cache"


def test_production_entry_point_publishes_through_the_production_skylight_connection(tmp_path, monkeypatch) -> None:
    from conftest import OfflineSuiteReachedSkylight

    from lunch_planner import main
    from lunch_planner.publication import skylight_adapter

    # Keep the developer's backend/.env out of the environment; the variables below are all it needs.
    monkeypatch.setattr(skylight_adapter, "_env_loaded", True)
    monkeypatch.setenv("SKYLIGHT_EMAIL", "parent@example.com")
    monkeypatch.setenv("SKYLIGHT_PASSWORD", "secret")
    monkeypatch.setenv("SKYLIGHT_FRAME_ID", "frame-1")
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "app.db")
    main.init_db()

    with pytest.raises(BaseException) as raised:
        TestClient(main.app, base_url="http://localhost").post("/api/send-day", json={"menu_date": "2026-08-12"})

    # Starlette's middleware wraps a BaseException raised in a route in an exception group.
    error = raised.value
    assert isinstance(error, OfflineSuiteReachedSkylight) or (
        isinstance(error, BaseExceptionGroup) and error.subgroup(OfflineSuiteReachedSkylight) is not None
    )
