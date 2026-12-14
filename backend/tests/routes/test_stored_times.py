"""Every time the planner stores carries its America/Chicago offset, and older naive rows still read."""

from __future__ import annotations

from conftest import ENTREES, MENU_DATE

OFFSET_NOW = "2026-08-12T12:00:00-05:00"  # the route fixture's School Clock, at noon Central


def _select(client, kid_id, selection=ENTREES[0], menu_date=MENU_DATE):
    return client.post("/api/select", json={"kid_id": kid_id, "menu_date": menu_date, "selection": selection})


def test_a_selection_change_is_recorded_with_its_chicago_offset(client, kid_ids):
    response = _select(client, kid_ids["Parker"])

    assert [entry["created_at"] for entry in response.json()["history"]] == [OFFSET_NOW]
    assert [entry["created_at"] for entry in client.get(f"/api/week?date={MENU_DATE}").json()["history"]] == [
        OFFSET_NOW
    ]


def test_a_meal_plan_publication_is_recorded_with_its_chicago_offset(client, kid_ids, app_module):
    _select(client, kid_ids["Parker"])
    app_module.school_clock.set(app_module.school_clock.now().replace(hour=13))

    sent = client.post("/api/send-day", json={"menu_date": MENU_DATE}).json()
    week = client.get(f"/api/week?date={MENU_DATE}").json()

    assert sent["ok"] is True
    assert week["selections"][MENU_DATE][str(kid_ids["Parker"])]["sent_at"] == "2026-08-12T13:00:00-05:00"
    assert [(entry["action"], entry["created_at"]) for entry in week["history"]] == [
        ("Sent to Skylight", "2026-08-12T13:00:00-05:00"),
        ("Selected", OFFSET_NOW),
    ]


def test_a_display_override_change_and_a_catalog_fetch_are_recorded_with_their_chicago_offset(client, app_module):
    assert client.post("/api/admin/sync").json()["ok"] is True
    app_module.school_clock.set(app_module.school_clock.now().replace(hour=14))
    assert client.post("/api/admin/override", json={"original": ENTREES[0], "replacement": "Pizza Friday"}).json()["ok"]

    with app_module.get_db() as conn:
        fetched = {row["fetched_at"] for row in conn.execute("SELECT fetched_at FROM menu_items")}
        updated = {row["updated_at"] for row in conn.execute("SELECT updated_at FROM menu_item_overrides")}
        created = {row["created_at"] for row in conn.execute("SELECT created_at FROM menu_item_overrides")}

    assert fetched == {OFFSET_NOW}
    assert updated == created == {"2026-08-12T14:00:00-05:00"}


def test_legacy_naive_times_still_read_beside_offset_times(client, kid_ids, app_module):
    with app_module.get_db() as conn:
        conn.execute(
            "INSERT INTO selection_history (kid_name, menu_date, selection, action, created_at) VALUES (?, ?, ?, ?, ?)",
            ("Kylee", MENU_DATE, ENTREES[1], "Selected", "2026-08-01T10:05:00"),
        )
        conn.execute(
            "INSERT INTO selections (kid_id, menu_date, selection, sent_at, sent_sitting_id) VALUES (?, ?, ?, ?, ?)",
            (kid_ids["Kylee"], MENU_DATE, ENTREES[1], "2026-08-01T10:06:00", "sitting-1"),
        )
        conn.commit()
    _select(client, kid_ids["Parker"])

    week = client.get(f"/api/week?date={MENU_DATE}").json()

    assert week["selections"][MENU_DATE][str(kid_ids["Kylee"])]["sent_at"] == "2026-08-01T10:06:00"
    assert week["selections"][MENU_DATE][str(kid_ids["Kylee"])]["publication_state"] == "published"
    assert [entry["created_at"] for entry in week["history"]] == [OFFSET_NOW, "2026-08-01T10:05:00"]
