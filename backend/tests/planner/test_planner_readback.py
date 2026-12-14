"""Tests for the display-resolved Planner Readback seam."""

from __future__ import annotations

from datetime import date, datetime

from conftest import InMemorySchoolMenuSource
from fastapi.encoders import jsonable_encoder
from school_time import NOW

from lunch_planner.menu_catalog.persistence import set_menu_override, store_menu_items
from lunch_planner.persistence.connection import get_db
from lunch_planner.persistence.schema import init_db
from lunch_planner.planner.models import MAKE_AT_HOME
from lunch_planner.planner.persistence import log_history
from lunch_planner.planner.readback import PlannerReadback, WeekPlannerReadback
from lunch_planner.school_clock import SCHOOL_TIME_ZONE, FixedSchoolClock
from lunch_planner.school_menu.breakfast import BreakfastSpecials
from lunch_planner.school_menu.models import DayMenu, Meal, MenuItem, SchoolCafeConfig
from lunch_planner.school_menu.week_menu import WeekMenu


def test_readback_resolves_display_text_and_keeps_global_history(tmp_path):
    db_path = tmp_path / "planner-readback.db"
    init_db(db_path)
    with get_db(db_path) as conn:
        parker_id = conn.execute("SELECT id FROM kids WHERE name = 'Parker'").fetchone()["id"]
        conn.execute(
            "INSERT INTO selections (kid_id, menu_date, selection) VALUES (?, ?, ?)",
            (parker_id, "2026-08-24", "CHEESE PIZZA"),
        )
        log_history(conn, "Parker", "2026-08-24", "CHEESE PIZZA", "Selected", NOW)
        log_history(conn, "Kylee", "2026-08-25", "HOT DOG", "Selected", NOW)
        conn.commit()
    set_menu_override("CHEESE PIZZA", "Pizza Friday", NOW, db_path)

    readback = PlannerReadback.read(db_path, ["2026-08-24"])

    assert readback.selections["2026-08-24"][parker_id]["selection"] == "Pizza Friday"
    assert readback.day_totals == {"2026-08-24": 1}
    assert readback.day_sent == {"2026-08-24": 0}
    assert [(entry["menu_date"], entry["selection"]) for entry in readback.history] == [
        ("2026-08-25", "Hot Dog"),
        ("2026-08-24", "Pizza Friday"),
    ]


CLOCK = FixedSchoolClock(datetime(2026, 8, 12, 9, 0, tzinfo=SCHOOL_TIME_ZONE))


def _read_week(db_path, ref, source, skylight_cfg=None) -> WeekPlannerReadback:
    week_menu = WeekMenu(source)
    return WeekPlannerReadback.read(db_path, ref, skylight_cfg, week_menu, BreakfastSpecials(week_menu), CLOCK)


def test_week_planner_readback_owns_the_complete_week_response(tmp_path):
    db_path = tmp_path / "week-planner.db"
    init_db(db_path)
    ref = date(2026, 8, 12)
    source = InMemorySchoolMenuSource().serve(
        Meal.LUNCH, DayMenu(date(2026, 8, 10), [MenuItem("Cheese Pizza", "LUNCH ENTREE")])
    )

    readback = _read_week(db_path, ref, source, {"frame_id": "frame-1"})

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
        "today": "2026-08-12",
        "school_cfg": {
            "school_id": "school-1",
            "serving_line": "TD Lunch Elementary",
            "meal_type": "Lunch",
            "grade": "02",
            "breakfast_serving_line": "Breakfast - ELE",
        },
        "skylight_cfg": {"frame_id": "frame-1"},
        "menu_error": None,
    }


def test_week_planner_readback_reports_the_lunch_school_menu_configuration(tmp_path):
    db_path = tmp_path / "week-config.db"
    init_db(db_path)
    source = InMemorySchoolMenuSource(SchoolCafeConfig("school-1"))

    payload = jsonable_encoder(_read_week(db_path, date(2026, 8, 12), source).as_payload())

    assert payload["school_cfg"] == {
        "school_id": "school-1",
        "serving_line": "TD Lunch Elementary",
        "meal_type": "Lunch",
        "grade": "02",
        "breakfast_serving_line": "Breakfast - ELE",
    }


def test_week_planner_readback_falls_back_to_the_live_breakfast_menu_for_each_school_date(tmp_path):
    db_path = tmp_path / "week-breakfast.db"
    init_db(db_path)
    source = InMemorySchoolMenuSource()
    for day, entree in ((10, "Cheese Pizza"), (11, "Turkey Hot Dog"), (12, "Chicken Nuggets")):
        source.serve(Meal.LUNCH, DayMenu(date(2026, 8, day), [MenuItem(entree, "LUNCH ENTREE")]))
    source.serve(Meal.BREAKFAST, DayMenu(date(2026, 8, 10), [MenuItem("French Toast Sticks", "BREAKFAST ENTREE")]))

    week_payload = _read_week(db_path, date(2026, 8, 10), source).as_payload()["week"]

    assert [(day["date"], day["breakfast"]) for day in week_payload] == [
        ("2026-08-10", "French Toast Sticks"),
        ("2026-08-11", None),
        ("2026-08-12", None),
    ]


def test_week_planner_readback_shows_no_breakfast_when_the_breakfast_menu_cannot_be_read(tmp_path):
    db_path = tmp_path / "week-breakfast-down.db"
    init_db(db_path)
    source = InMemorySchoolMenuSource().serve(
        Meal.LUNCH, DayMenu(date(2026, 8, 10), [MenuItem("Cheese Pizza", "LUNCH ENTREE")])
    )
    source.fail(RuntimeError("offline"), Meal.BREAKFAST)

    payload = _read_week(db_path, date(2026, 8, 10), source).as_payload()

    assert [(day["entrees"], day["breakfast"]) for day in payload["week"]] == [(["Cheese Pizza"], None)]
    assert payload["menu_error"] is None


def test_week_planner_readback_prefers_the_catalog_breakfast_over_the_live_menu(tmp_path):
    db_path = tmp_path / "week-breakfast-catalog.db"
    init_db(db_path)
    store_menu_items([(date(2026, 8, 10), [(date(2026, 8, 10), "WAFFLES", "BREAKFAST ENTREE")])], NOW, db_path)
    source = InMemorySchoolMenuSource().serve(
        Meal.LUNCH, DayMenu(date(2026, 8, 10), [MenuItem("Cheese Pizza", "LUNCH ENTREE")])
    )
    source.serve(Meal.BREAKFAST, DayMenu(date(2026, 8, 10), [MenuItem("FRENCH TOAST STICKS", "BREAKFAST ENTREE")]))

    payload = _read_week(db_path, date(2026, 8, 10), source).as_payload()

    assert [day["breakfast"] for day in payload["week"]] == ["Waffles"]


def test_readback_presents_pending_published_and_make_at_home_states(tmp_path):
    db_path = tmp_path / "publication-state.db"
    init_db(db_path)
    with get_db(db_path) as conn:
        kid_ids = {row["name"]: row["id"] for row in conn.execute("SELECT id, name FROM kids").fetchall()}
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


def test_week_route_shows_the_live_breakfast_special_from_the_school_menu_source(app_module, client):
    app_module.school_menu.serve(
        Meal.BREAKFAST, DayMenu(date(2026, 8, 12), [MenuItem("FRENCH TOAST STICKS", "BREAKFAST ENTREE")])
    )

    week = client.get("/api/week?date=2026-08-12").json()["week"]

    assert {day["date"]: day["breakfast"] for day in week}["2026-08-12"] == "French Toast Sticks"


def test_week_route_reads_each_meal_once_per_week_within_the_cache_window(app_module, client):
    client.get("/api/week?date=2026-08-12")
    client.get("/api/week?date=2026-08-13")

    assert sorted(meal.value for meal, _ in app_module.school_menu.fetches) == sorted(
        [Meal.BREAKFAST.value, Meal.LUNCH.value]
    )
