"""Behavior tests for the current Month Planner Readback contract."""

from __future__ import annotations

from datetime import date, datetime

from conftest import ENTREES
from school_time import NOW

from lunch_planner.menu_catalog.persistence import log_sync_attempt
from lunch_planner.menu_catalog.refresh import MenuCatalogRefreshResult
from lunch_planner.persistence.connection import get_db
from lunch_planner.planner.models import MAKE_AT_HOME
from lunch_planner.school_clock import SCHOOL_TIME_ZONE


def test_current_month_readback_summarizes_selection_publication_states(client, app_module, kid_ids, skylight):
    current_date = date(2026, 8, 12)
    today = current_date.isoformat()
    client.post("/api/select", json={"kid_id": kid_ids["Parker"], "menu_date": today, "selection": ENTREES[0]})
    client.post("/api/select", json={"kid_id": kid_ids["Kylee"], "menu_date": today, "selection": MAKE_AT_HOME})
    client.post("/api/send-day", json={"menu_date": today})
    with get_db(app_module.DB_PATH) as conn:
        conn.execute(
            "UPDATE selections SET sent_at = ? WHERE kid_id = ? AND menu_date = ?",
            (f"{today}T12:00:00", kid_ids["Kylee"], today),
        )
        conn.commit()

    response = client.get("/api/month")

    assert response.status_code == 200
    data = response.json()
    assert data["month"] == today[:7]
    assert data["today"] == today
    assert data["day_totals"][today] == 2
    assert data["selections"][today][str(kid_ids["Parker"])]["publication_state"] == "published"
    assert data["selections"][today][str(kid_ids["Kylee"])]["publication_state"] == "make_at_home"


def test_month_readback_uses_an_addressable_month_and_safely_falls_back(client):

    september = client.get("/api/month?month=2026-09").json()
    invalid = client.get("/api/month?month=September").json()

    assert september["month"] == "2026-09"
    assert september["today"] == "2026-08-12"
    assert september["prev_month"] == "2026-08"
    assert september["next_month"] == "2026-10"
    assert september["current_month"] == "2026-08"
    assert invalid["month"] == "2026-08"


def test_month_readback_qualifies_dates_from_the_local_menu_catalog_only(app_module, client, kid_ids):
    client.post("/api/select", json={"kid_id": kid_ids["Parker"], "menu_date": "2026-08-13", "selection": ENTREES[0]})
    with get_db(app_module.DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO menu_items (menu_date, description, category, week_start, fetched_at)
            VALUES ('2026-08-12', 'CHEESE PIZZA', 'LUNCH ENTREE', '2026-08-10', '2026-08-10T03:00:00')
            """
        )
        conn.commit()
    log_sync_attempt(
        app_module.DB_PATH,
        MenuCatalogRefreshResult(datetime(2026, 8, 10, 3), "refreshed", "done", weeks_fetched=4),
    )

    data = client.get("/api/month?month=2026-08").json()

    assert data["availability"]["2026-08-12"] == "available"
    assert data["availability"]["2026-08-13"] == "menu_unavailable"
    assert data["availability"]["2026-08-15"] == "non_school"
    assert data["selections"]["2026-08-13"][str(kid_ids["Parker"])]["selection"] == "Cheese Pizza"
    assert data["menu_catalog_freshness"] == "2026-08-10T03:00:00"
    assert app_module.school_menu.fetches == []


def test_month_readback_includes_breakfast_specials_from_local_catalog(app_module, client):
    from lunch_planner.menu_catalog.persistence import set_menu_override, store_menu_items

    store_menu_items(
        [
            (
                date(2026, 8, 10),
                [
                    # 2026-08-10: Hot entree + staple
                    (date(2026, 8, 10), "FRENCH TOAST STICKS", "BREAKFAST ENTREE"),
                    (date(2026, 8, 10), "CINNAMON TOAST CRUNCH", "BREAKFAST ENTREE"),
                    # 2026-08-11: Only staples
                    (date(2026, 8, 11), "YOGURT & GRANOLA", "BREAKFAST ENTREE"),
                    (date(2026, 8, 11), "TRIX", "BREAKFAST ENTREE"),
                    # 2026-08-12: Breakfast Taco with display override
                    (date(2026, 8, 12), "BREAKFAST TACO", "BREAKFAST ENTREE"),
                ],
            )
        ],
        NOW,
        app_module.DB_PATH,
    )
    set_menu_override("BREAKFAST TACO", "Warm Breakfast Taco", NOW, app_module.DB_PATH)

    data = client.get("/api/month?month=2026-08").json()

    assert "breakfast_specials" in data
    specials = data["breakfast_specials"]
    assert specials["2026-08-10"] == "French Toast Sticks"
    assert specials["2026-08-11"] == "Assorted Cereal & Yogurt"
    assert specials["2026-08-12"] == "Warm Breakfast Taco"
    # Day with no items (student holiday / no menu)
    assert specials["2026-08-13"] is None
    # Weekend
    assert specials["2026-08-15"] is None
    assert specials["2026-08-16"] is None


def test_week_and_month_readbacks_agree_on_the_school_date_in_the_evening(app_module, client):
    # 21:00 Central is already the next day in UTC.
    app_module.school_clock.set(datetime(2026, 8, 12, 21, 0, tzinfo=SCHOOL_TIME_ZONE))

    week = client.get("/api/week").json()
    month = client.get("/api/month").json()

    assert week["today"] == month["today"] == "2026-08-12"
    assert week["ref"] == "2026-08-12"
    assert [day["date"] for day in week["week"]][0] == "2026-08-10"


def test_a_new_refresh_attempt_is_recorded_with_its_chicago_offset_beside_legacy_naive_attempts(app_module, client):
    log_sync_attempt(
        app_module.DB_PATH,
        MenuCatalogRefreshResult(datetime(2026, 8, 1, 3), "refreshed", "done", weeks_fetched=4),
    )

    assert client.post("/api/admin/sync").json()["ok"] is True

    assert client.get("/api/month").json()["menu_catalog_freshness"] == "2026-08-12T12:00:00-05:00"
    attempts = client.get("/api/admin").json()["attempts"]
    assert [attempt["attempted_at"] for attempt in attempts] == ["2026-08-12T12:00:00-05:00", "2026-08-01T03:00:00"]


def test_a_weekday_with_only_breakfast_in_the_catalog_is_menu_unavailable(app_module, client):
    from lunch_planner.menu_catalog.persistence import store_menu_items

    store_menu_items(
        [
            (
                date(2026, 8, 10),
                [
                    (date(2026, 8, 11), "FRENCH TOAST STICKS", "BREAKFAST ENTREE"),
                    (date(2026, 8, 12), "CHEESE PIZZA", "LUNCH ENTREE"),
                    (date(2026, 8, 13), "WAFFLES", "Breakfast Entree"),
                    (date(2026, 8, 13), "HOT DOG", "SIDE"),
                    (date(2026, 8, 12), "TRIX", "BREAKFAST ENTREE"),
                    (date(2026, 8, 14), "BANANA", "BREAKFAST SIDE"),
                ],
            )
        ],
        NOW,
        app_module.DB_PATH,
    )

    data = client.get("/api/month?month=2026-08").json()

    assert data["availability"]["2026-08-11"] == "menu_unavailable"
    assert data["availability"]["2026-08-12"] == "available"
    assert data["availability"]["2026-08-13"] == "available"
    assert data["availability"]["2026-08-14"] == "menu_unavailable"
    assert data["breakfast_specials"]["2026-08-11"] == "French Toast Sticks"
