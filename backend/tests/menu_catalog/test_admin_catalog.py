"""Tests for the source-unique Display Override catalog returned to administration."""

from __future__ import annotations

from datetime import datetime, timedelta

from conftest import InMemorySchoolMenuSource
from fastapi.testclient import TestClient
from in_memory_skylight import InMemorySkylightConnection

from lunch_planner.application import create_app
from lunch_planner.menu_catalog.refresh import MenuCatalogRefresh
from lunch_planner.publication.breakfast_publisher import BreakfastDateOutcome
from lunch_planner.school_clock import SCHOOL_TIME_ZONE, FixedSchoolClock
from lunch_planner.school_menu.breakfast import BreakfastSpecials
from lunch_planner.school_menu.models import DayMenu, Meal, MenuItem, get_week_dates
from lunch_planner.school_menu.week_menu import WeekMenu


def _store_menu_item(app_module, menu_date: str, description: str, category: str = "LUNCH ENTREE") -> None:
    with app_module.get_db() as conn:
        conn.execute(
            """
            INSERT INTO menu_items (menu_date, description, category, week_start, fetched_at)
            VALUES (?, ?, ?, '2026-08-10', '2026-08-01T00:00:00')
            """,
            (menu_date, description, category),
        )
        conn.commit()


def test_admin_returns_unique_display_resolved_catalog(client, app_module):
    _store_menu_item(app_module, "2026-08-11", "CHEESE PIZZA")
    _store_menu_item(app_module, "2026-08-12", "CHEESE PIZZA")
    _store_menu_item(app_module, "2026-08-12", "HOT DOG")

    client.post(
        "/api/admin/override",
        json={"original": "CHEESE PIZZA", "replacement": "Pizza Friday"},
    )
    catalog = client.get("/api/admin")

    assert catalog.status_code == 200
    data = catalog.json()
    assert set(data) == {"items", "attempts", "last_success"}
    assert data["items"] == [
        {
            "description": "HOT DOG",
            "category": "LUNCH ENTREE",
            "display_description": "Hot Dog",
        },
        {
            "description": "CHEESE PIZZA",
            "category": "LUNCH ENTREE",
            "display_description": "Pizza Friday",
        },
    ]

    client.post(
        "/api/admin/override",
        json={"original": "CHEESE PIZZA", "replacement": ""},
    )
    cleared_catalog = client.get("/api/admin").json()
    assert cleared_catalog["items"][0]["display_description"] == "Cheese Pizza"


def test_manual_refresh_route_reports_and_keeps_the_breakfast_publication_summary(tmp_path):
    class Breakfast:
        def publish(self, dates, adapter=None):
            return [
                BreakfastDateOutcome(d.isoformat(), "failed", message="Skylight down")
                if index < 2
                else BreakfastDateOutcome(d.isoformat(), "updated")
                for index, d in enumerate(dates)
            ]

    # The route refreshes from the School Date; serve every Monday the four refresh weeks can start on.
    school_clock = FixedSchoolClock(datetime(2026, 8, 12, 9, 0, tzinfo=SCHOOL_TIME_ZONE))
    source = InMemorySchoolMenuSource()
    this_monday = get_week_dates(school_clock.today())[0]
    for monday in (this_monday + timedelta(weeks=offset) for offset in range(5)):
        source.serve(Meal.LUNCH, DayMenu(monday, [MenuItem("CHEESE PIZZA", "LUNCH ENTREE")]))
        source.serve(Meal.BREAKFAST, DayMenu(monday, [MenuItem("FRENCH TOAST STICKS", "BREAKFAST ENTREE")]))
    database_path = tmp_path / "app.db"
    week_menu = WeekMenu(source)
    app = create_app(
        lambda: database_path,
        skylight=InMemorySkylightConnection(),
        week_menu=week_menu,
        breakfast_specials=BreakfastSpecials(week_menu),
        school_clock=school_clock,
        report_failure=lambda _message: None,
        refresh_factory=lambda db_path: MenuCatalogRefresh(db_path, source, Breakfast(), school_clock),
        static_dir=tmp_path / "static",
        allowed_hosts=["testserver"],
    )

    with TestClient(app) as client:
        response = client.post("/api/admin/sync")
        attempts = client.get("/api/admin").json()["attempts"]

    assert response.status_code == 200
    assert response.json() == {
        "ok": True,
        "message": "Synced 8 items across 4 weeks. Breakfast: 18 updated, 2 failed (Skylight down)",
    }
    assert [attempt["breakfast_summary"] for attempt in attempts] == ["Breakfast: 18 updated, 2 failed (Skylight down)"]


def test_admin_returns_breakfast_items_and_supports_overrides(client, app_module):
    _store_menu_item(app_module, "2026-08-11", "CHEESE PIZZA", category="LUNCH ENTREE")
    _store_menu_item(app_module, "2026-08-11", "FRENCH TOAST STICKS", category="BREAKFAST ENTREE")

    catalog = client.get("/api/admin")
    assert catalog.status_code == 200
    items = catalog.json()["items"]
    assert any(
        item["description"] == "FRENCH TOAST STICKS" and item["category"] == "BREAKFAST ENTREE" for item in items
    )

    # Pin display override on breakfast item
    override_resp = client.post(
        "/api/admin/override",
        json={"original": "FRENCH TOAST STICKS", "replacement": "Crispy French Toast Sticks"},
    )
    assert override_resp.status_code == 200

    updated_catalog = client.get("/api/admin").json()
    breakfast_entry = next(item for item in updated_catalog["items"] if item["description"] == "FRENCH TOAST STICKS")
    assert breakfast_entry["display_description"] == "Crispy French Toast Sticks"
