"""Behavior tests for the current Month Planner Readback contract."""

from __future__ import annotations

from datetime import date, datetime

from conftest import ENTREES

from lunch_planner.menu_catalog.persistence import log_sync_attempt
from lunch_planner.menu_catalog.refresh import MenuCatalogRefreshResult
from lunch_planner.persistence.connection import get_db
from lunch_planner.planner import readback as planner_readback
from lunch_planner.planner.models import MAKE_AT_HOME


def test_current_month_readback_summarizes_selection_publication_states(
    client, app_module, kid_ids, monkeypatch, skylight
):
    current_date = date(2026, 8, 12)
    monkeypatch.setattr(planner_readback, "_school_today", lambda: current_date)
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


def test_month_readback_uses_an_addressable_month_and_safely_falls_back(client, monkeypatch):
    monkeypatch.setattr(planner_readback, "_school_today", lambda: date(2026, 8, 12))

    september = client.get("/api/month?month=2026-09").json()
    invalid = client.get("/api/month?month=September").json()

    assert september["month"] == "2026-09"
    assert september["today"] == "2026-08-12"
    assert september["prev_month"] == "2026-08"
    assert september["next_month"] == "2026-10"
    assert september["current_month"] == "2026-08"
    assert invalid["month"] == "2026-08"


def test_month_readback_qualifies_dates_from_the_local_menu_catalog_only(
    app_module, client, kid_ids, monkeypatch
):
    monkeypatch.setattr(planner_readback, "_school_today", lambda: date(2026, 8, 12))
    monkeypatch.setattr(
        planner_readback,
        "read_week_menu",
        lambda *_args: (_ for _ in ()).throw(AssertionError("month readback must not fetch a weekly menu")),
    )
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


def test_month_readback_includes_breakfast_specials_from_local_catalog(app_module, client, monkeypatch):
    monkeypatch.setattr(planner_readback, "_school_today", lambda: date(2026, 8, 12))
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
        app_module.DB_PATH,
    )
    set_menu_override("BREAKFAST TACO", "Warm Breakfast Taco", app_module.DB_PATH)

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

