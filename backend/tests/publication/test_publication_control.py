"""Tests for route-facing Meal-plan Publication coordination."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest
from conftest import InMemorySchoolMenuSource
from in_memory_skylight import TEST_CREDENTIALS, InMemorySkylightAdapter, InMemorySkylightConnection
from school_time import CLOCK

from lunch_planner.persistence.connection import get_db
from lunch_planner.persistence.schema import init_db
from lunch_planner.publication import control
from lunch_planner.publication.breakfast_publisher import BreakfastPublisher
from lunch_planner.publication.control import PublicationControl
from lunch_planner.school_menu.breakfast import BreakfastSpecials
from lunch_planner.school_menu.week_menu import WeekMenu

NOT_CONFIGURED = "Skylight is not configured: set SKYLIGHT_EMAIL, SKYLIGHT_PASSWORD and SKYLIGHT_FRAME_ID in .env."


def _breakfast_specials() -> BreakfastSpecials:
    """The Breakfast Special over an in-memory School Menu Source that serves no breakfast."""
    return BreakfastSpecials(WeekMenu(InMemorySchoolMenuSource()))


def _control(db_path, adapter: InMemorySkylightAdapter) -> PublicationControl:
    """Publication control over a Skylight Connection that opens the given in-memory adapter."""
    skylight = InMemorySkylightConnection(adapter)
    breakfast = BreakfastPublisher(db_path, skylight, _breakfast_specials(), live_fallback=True)
    return PublicationControl(db_path, skylight, breakfast, CLOCK)


def test_control_returns_normalized_publication_and_refreshed_readback(tmp_path):
    db_path = tmp_path / "publication-control.db"
    init_db(db_path)
    with get_db(db_path) as conn:
        parker_id = conn.execute("SELECT id FROM kids WHERE name = 'Parker'").fetchone()["id"]
        conn.execute(
            "INSERT INTO selections (kid_id, menu_date, selection) VALUES (?, ?, ?)",
            (parker_id, "2026-08-24", "Cheese Pizza"),
        )
        conn.commit()

    skylight = InMemorySkylightAdapter()
    controlled = _control(db_path, skylight).publish([date(2026, 8, 24)])

    assert controlled.error is None
    assert controlled.date_results[0].ok is True
    assert [kid.status for kid in controlled.date_results[0].results] == ["sent", "skipped"]
    assert controlled.day_totals == {"2026-08-24": 2}
    assert controlled.day_sent == {"2026-08-24": 1}
    assert controlled.history[0]["action"] == "Sent to Skylight"
    assert controlled.as_day_payload()["results"] == [
        {"kid_name": "Parker", "selection": "Cheese Pizza", "status": "sent"},
        {"kid_name": "Kylee", "selection": "__MAKE_AT_HOME__", "status": "skipped"},
    ]
    assert skylight.closed is True


def test_control_reports_missing_frame_without_logging_in(tmp_path):
    db_path = tmp_path / "publication-control.db"
    init_db(db_path)
    skylight = InMemorySkylightConnection(credentials=replace(TEST_CREDENTIALS, frame_id=""))

    with get_db(db_path) as conn:
        parker_id = conn.execute("SELECT id FROM kids WHERE name = 'Parker'").fetchone()["id"]
        conn.execute(
            "INSERT INTO selections (kid_id, menu_date, selection) VALUES (?, ?, ?)",
            (parker_id, "2026-08-24", "Cheese Pizza"),
        )
        conn.commit()

    breakfast = BreakfastPublisher(db_path, skylight, _breakfast_specials(), live_fallback=True)
    controlled = PublicationControl(db_path, skylight, breakfast, CLOCK).publish([date(2026, 8, 24)])

    assert controlled.error == NOT_CONFIGURED
    assert controlled.date_results == []
    assert controlled.day_totals == {"2026-08-24": 1}
    assert controlled.day_sent == {"2026-08-24": 0}
    assert controlled.history == []
    assert controlled.as_day_payload()["day_totals"] == {"2026-08-24": 1}
    assert controlled.as_day_payload()["breakfast"] == {
        "ok": True,
        "message": "Breakfast: 1 skipped (Skylight not configured)",
    }
    assert skylight.opened == 0


def test_day_route_keeps_readback_when_frame_is_missing(client, app_module, monkeypatch):
    monkeypatch.setattr(app_module.skylight, "credentials", replace(TEST_CREDENTIALS, frame_id=""))

    response = client.post("/api/send-day", json={"menu_date": "2026-08-12"})

    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is False
    assert data["day_totals"] == {"2026-08-12": 0}
    assert data["day_sent"] == {"2026-08-12": 0}
    assert data["history"] == []


def test_control_reports_multi_date_make_at_home_and_partial_outcomes(tmp_path):
    db_path = tmp_path / "publication-control.db"
    init_db(db_path)
    with get_db(db_path) as conn:
        parker_id = conn.execute("SELECT id FROM kids WHERE name = 'Parker'").fetchone()["id"]
        kylee_id = conn.execute("SELECT id FROM kids WHERE name = 'Kylee'").fetchone()["id"]
        conn.executemany(
            "INSERT INTO selections (kid_id, menu_date, selection) VALUES (?, ?, ?)",
            [
                (parker_id, "2026-08-24", "Cheese Pizza"),
                (kylee_id, "2026-08-25", "Hot Dog"),
            ],
        )
        conn.commit()

    skylight = InMemorySkylightAdapter()
    skylight.fail("create_recipe", "K- Hot Dog")
    controlled = _control(db_path, skylight).publish([date(2026, 8, 24), date(2026, 8, 25)])

    assert controlled.error is None
    assert [(result.menu_date, result.ok) for result in controlled.date_results] == [
        ("2026-08-24", True),
        ("2026-08-25", False),
    ]
    assert [kid.status for kid in controlled.date_results[0].results] == [
        "sent",
        "skipped",
    ]
    assert controlled.day_totals == {"2026-08-24": 2, "2026-08-25": 2}
    assert controlled.day_sent == {"2026-08-24": 1, "2026-08-25": 0}
    week_payload = controlled.as_week_payload()
    assert week_payload["ok"] is False
    assert week_payload["sent"] == 1
    assert week_payload["skipped"] == 2
    assert {result["status"] for result in week_payload["results"]} == {"sent", "skipped", "error"}
    assert week_payload["errors"] == ["recipe_creation(Kylee): simulated create_recipe failure"]


def test_control_preserves_unowned_sittings(tmp_path):
    db_path = tmp_path / "publication-control.db"
    init_db(db_path)
    with get_db(db_path) as conn:
        parker_id = conn.execute("SELECT id FROM kids WHERE name = 'Parker'").fetchone()["id"]
        conn.execute(
            "INSERT INTO selections (kid_id, menu_date, selection) VALUES (?, ?, ?)",
            (parker_id, "2026-08-12", "Cheese Pizza"),
        )
        conn.commit()

    skylight = InMemorySkylightAdapter()
    skylight.seed("P- Old School Lunch", "2026-08-12")
    skylight.seed("Family Taco Night", "2026-08-12")
    controlled = _control(db_path, skylight).publish([date(2026, 8, 12)])

    assert controlled.date_results[0].deleted == 1
    assert skylight.summaries() == ["Family Taco Night", "P- Cheese Pizza"]


def test_breakfast_failure_is_reported_beside_published_selections(tmp_path):
    db_path = tmp_path / "publication-control.db"
    init_db(db_path)
    with get_db(db_path) as conn:
        parker_id = conn.execute("SELECT id FROM kids WHERE name = 'Parker'").fetchone()["id"]
        conn.execute(
            "INSERT INTO selections (kid_id, menu_date, selection) VALUES (?, ?, ?)",
            (parker_id, "2026-08-24", "Cheese Pizza"),
        )
        conn.commit()

    skylight = InMemorySkylightAdapter()
    del skylight.categories["Breakfast"]  # Without a Breakfast meal category every breakfast date fails.
    controlled = _control(db_path, skylight).publish([date(2026, 8, 24)])

    for payload in (controlled.as_day_payload(), controlled.as_week_payload()):
        assert payload["ok"] is True
        assert payload["breakfast"] == {
            "ok": False,
            "message": "Breakfast: 1 failed (Could not find a 'Breakfast' meal category on this Skylight frame.)",
        }


def test_publish_routes_include_the_breakfast_result(client):
    day = client.post("/api/send-day", json={"menu_date": "2026-08-12"}).json()
    week = client.post("/api/send-week", json={"date": "2026-08-12"}).json()

    for payload in (day, week):
        assert set(payload["breakfast"]) == {"ok", "message"}
        assert payload["breakfast"]["message"].startswith("Breakfast: ")


def test_lunch_publication_crash_reports_breakfast_as_not_published(tmp_path, monkeypatch):
    db_path = tmp_path / "publication-control.db"
    init_db(db_path)

    class CrashingPublisher:
        def __init__(self, *_args):
            pass

        def publish(self, _dates):
            raise RuntimeError("lunch crashed")

    monkeypatch.setattr(control, "MealPlanPublisher", CrashingPublisher)

    controlled = _control(db_path, InMemorySkylightAdapter()).publish([date(2026, 8, 24), date(2026, 8, 25)])

    assert controlled.error == "RuntimeError: lunch crashed"
    for payload in (controlled.as_day_payload(), controlled.as_week_payload()):
        assert payload["breakfast"] == {
            "ok": False,
            "message": "Breakfast: 2 failed (not published because lunch publishing failed)",
        }


@pytest.mark.parametrize("missing", ["email", "password", "frame_id"])
def test_publish_routes_report_an_incomplete_skylight_setup_as_not_configured(client, app_module, missing):
    app_module.skylight.credentials = replace(TEST_CREDENTIALS, **{missing: ""})

    day = client.post("/api/send-day", json={"menu_date": "2026-08-12"}).json()
    week = client.post("/api/send-week", json={"date": "2026-08-12"}).json()

    assert (day["ok"], day["message"]) == (False, NOT_CONFIGURED)
    assert day["breakfast"] == {"ok": True, "message": "Breakfast: 1 skipped (Skylight not configured)"}
    assert (week["ok"], week["message"]) == (False, NOT_CONFIGURED)
    assert week["breakfast"] == {"ok": True, "message": "Breakfast: 5 skipped (Skylight not configured)"}
    assert app_module.skylight.opened == 0
    for payload in (day, week):
        assert "secret" not in str(payload)
        assert "test@example.com" not in str(payload)
