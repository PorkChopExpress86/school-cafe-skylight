"""Tests for the display-resolved Planner Readback seam."""

from __future__ import annotations

from datetime import date

from lunch_planner.menu_catalog.persistence import set_menu_override
from lunch_planner.persistence.connection import get_db
from lunch_planner.persistence.schema import init_db
from lunch_planner.planner import readback as planner_readback
from lunch_planner.planner.models import MAKE_AT_HOME
from lunch_planner.planner.persistence import log_history
from lunch_planner.planner.readback import PlannerReadback, WeekPlannerReadback
from lunch_planner.school_menu.models import DayMenu, MenuItem
from lunch_planner.school_menu.week_menu import WeekMenuRead


def test_readback_resolves_display_text_and_keeps_global_history(tmp_path):
    db_path = tmp_path / "planner-readback.db"
    init_db(db_path)
    with get_db(db_path) as conn:
        parker_id = conn.execute("SELECT id FROM kids WHERE name = 'Parker'").fetchone()["id"]
        conn.execute(
            "INSERT INTO selections (kid_id, menu_date, selection) VALUES (?, ?, ?)",
            (parker_id, "2026-08-24", "CHEESE PIZZA"),
        )
        log_history(conn, "Parker", "2026-08-24", "CHEESE PIZZA", "Selected")
        log_history(conn, "Kylee", "2026-08-25", "HOT DOG", "Selected")
        conn.commit()
    set_menu_override("CHEESE PIZZA", "Pizza Friday", db_path)

    readback = PlannerReadback.read(db_path, ["2026-08-24"])

    assert readback.selections["2026-08-24"][parker_id]["selection"] == "Pizza Friday"
    assert readback.day_totals == {"2026-08-24": 1}
    assert readback.day_sent == {"2026-08-24": 0}
    assert [(entry["menu_date"], entry["selection"]) for entry in readback.history] == [
        ("2026-08-25", "Hot Dog"),
        ("2026-08-24", "Pizza Friday"),
    ]


def test_week_planner_readback_owns_the_complete_week_response(monkeypatch, tmp_path):
    db_path = tmp_path / "week-planner.db"
    init_db(db_path)
    ref = date(2026, 8, 12)
    week = [DayMenu(date(2026, 8, 10), [MenuItem("Cheese Pizza", "LUNCH ENTREE")])]
    monkeypatch.setattr(
        planner_readback,
        "read_week_menu",
        lambda _ref, _path: WeekMenuRead(week, None),
    )
    monkeypatch.setattr(planner_readback, "_published_skylight_config", lambda: {"frame_id": "frame-1"})

    readback = WeekPlannerReadback.read(db_path, ref)

    assert readback.as_payload() == {
        "week": [{"date": "2026-08-10", "weekday": "Monday", "entrees": ["Cheese Pizza"], "breakfast": None}],
        "kids": [
            {"id": 1, "name": "Parker", "color": "#3B82F6", "prefix": "P-"},
            {"id": 2, "name": "Kylee", "color": "#EC4899", "prefix": "K-"},
        ],
        "selections": {},
        "day_totals": {
            "2026-08-10": 0,
            "2026-08-11": 0,
            "2026-08-12": 0,
            "2026-08-13": 0,
            "2026-08-14": 0,
        },
        "day_sent": {
            "2026-08-10": 0,
            "2026-08-11": 0,
            "2026-08-12": 0,
            "2026-08-13": 0,
            "2026-08-14": 0,
        },
        "history": [],
        "ref": "2026-08-12",
        "prev_week": "2026-08-05",
        "next_week": "2026-08-19",
        "today": date.today().isoformat(),
        "school_cfg": None,
        "skylight_cfg": {"frame_id": "frame-1"},
        "menu_error": None,
    }


def test_week_planner_readback_resolves_featured_breakfast_specials(monkeypatch, tmp_path):
    db_path = tmp_path / "week-breakfast.db"
    init_db(db_path)
    ref = date(2026, 8, 10)
    lunch_week = [
        DayMenu(date(2026, 8, 10), [MenuItem("Cheese Pizza", "LUNCH ENTREE")]),
        DayMenu(date(2026, 8, 11), [MenuItem("Turkey Hot Dog", "LUNCH ENTREE")]),
        DayMenu(date(2026, 8, 12), [MenuItem("Chicken Nuggets", "LUNCH ENTREE")]),
    ]
    monkeypatch.setattr(
        planner_readback,
        "read_week_menu",
        lambda _ref, _path: WeekMenuRead(lunch_week, None),
    )
    monkeypatch.setattr(planner_readback, "_published_skylight_config", lambda: None)

    # Insert breakfast items in SQLite
    from lunch_planner.menu_catalog.persistence import store_menu_items
    store_menu_items(
        [
            (
                date(2026, 8, 10),
                [
                    # 2026-08-10 has hot entree + staples
                    (date(2026, 8, 10), "FRENCH TOAST STICKS", "BREAKFAST ENTREE"),
                    (date(2026, 8, 10), "CINNAMON TOAST CRUNCH", "BREAKFAST ENTREE"),
                    # 2026-08-11 has only staples
                    (date(2026, 8, 11), "COCOA PUFFS", "BREAKFAST ENTREE"),
                    (date(2026, 8, 11), "YOGURT & GRANOLA", "BREAKFAST ENTREE"),
                    # 2026-08-12 has no breakfast items
                ],
            )
        ],
        db_path,
    )
    set_menu_override("FRENCH TOAST STICKS", "French Toast Sticks w/ Berries", db_path)

    readback = WeekPlannerReadback.read(db_path, ref)
    week_payload = readback.as_payload()["week"]

    assert len(week_payload) == 3
    # 2026-08-10 resolved hot entree with override
    assert week_payload[0]["date"] == "2026-08-10"
    assert week_payload[0]["breakfast"] == "French Toast Sticks w/ Berries"
    # 2026-08-11 fallback because only staples
    assert week_payload[1]["date"] == "2026-08-11"
    assert week_payload[1]["breakfast"] == "Assorted Cereal & Yogurt"
    # 2026-08-12 no breakfast items
    assert week_payload[2]["date"] == "2026-08-12"
    assert week_payload[2]["breakfast"] is None


def test_week_planner_readback_falls_back_individually_for_missing_breakfast_dates(monkeypatch, tmp_path):
    db_path = tmp_path / "week-breakfast-fallback.db"
    init_db(db_path)
    ref = date(2026, 8, 10)
    lunch_week = [
        DayMenu(date(2026, 8, 10), [MenuItem("Cheese Pizza", "LUNCH ENTREE")]),
        DayMenu(date(2026, 8, 11), [MenuItem("Turkey Hot Dog", "LUNCH ENTREE")]),
    ]
    monkeypatch.setattr(
        planner_readback,
        "read_week_menu",
        lambda _ref, _path: WeekMenuRead(lunch_week, None),
    )
    monkeypatch.setattr(planner_readback, "_published_skylight_config", lambda: None)

    # In DB: only Monday 2026-08-10 has breakfast stored
    from lunch_planner.menu_catalog.persistence import store_menu_items

    store_menu_items(
        [
            (
                date(2026, 8, 10),
                [(date(2026, 8, 10), "FRENCH TOAST STICKS", "BREAKFAST ENTREE")],
            )
        ],
        db_path,
    )

    # In School Menu Source / read_week_breakfast: Tuesday 2026-08-11 has breakfast, including sides
    breakfast_week = [
        DayMenu(date(2026, 8, 10), [MenuItem("Old Pancakes", "BREAKFAST ENTREE")]),
        DayMenu(
            date(2026, 8, 11),
            [
                MenuItem("Chocolate Milk", "BREAKFAST MILK"),
                MenuItem("Breakfast Taco", "BREAKFAST ENTREE"),
            ],
        ),
    ]
    monkeypatch.setattr(
        planner_readback,
        "read_week_breakfast",
        lambda _ref, _path: WeekMenuRead(breakfast_week, None),
    )

    readback = WeekPlannerReadback.read(db_path, ref)
    week_payload = readback.as_payload()["week"]

    assert len(week_payload) == 2
    # Monday comes from DB
    assert week_payload[0]["date"] == "2026-08-10"
    assert week_payload[0]["breakfast"] == "French Toast Sticks"
    # Tuesday was missing from DB, falls back individually to read_week_breakfast using day.entrees
    assert week_payload[1]["date"] == "2026-08-11"
    assert week_payload[1]["breakfast"] == "Breakfast Taco"




def test_readback_presents_pending_published_and_make_at_home_states(tmp_path):
    db_path = tmp_path / "publication-state.db"
    init_db(db_path)
    with get_db(db_path) as conn:
        kid_ids = {
            row["name"]: row["id"] for row in conn.execute("SELECT id, name FROM kids").fetchall()
        }
        conn.executemany(
            """
            INSERT INTO selections (kid_id, menu_date, selection, sent_at, sent_sitting_id)
            VALUES (?, '2026-08-24', ?, ?, ?)
            """,
            [
                (kid_ids["Parker"], "CHEESE PIZZA", "2026-08-24T12:00:00", "sitting-1"),
                (kid_ids["Kylee"], MAKE_AT_HOME, "2026-08-24T12:00:00", None),
            ],
        )
        conn.commit()

    readback = PlannerReadback.read(db_path, ["2026-08-24", "2026-08-25"])

    assert readback.selections["2026-08-24"][kid_ids["Parker"]]["publication_state"] == "published"
    assert readback.selections["2026-08-24"][kid_ids["Kylee"]]["publication_state"] == "make_at_home"
    assert readback.day_sent == {"2026-08-24": 1, "2026-08-25": 0}
