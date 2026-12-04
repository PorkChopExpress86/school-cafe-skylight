"""Tests for the display-resolved Planner Readback seam."""

from __future__ import annotations

from datetime import date

from fastapi.encoders import jsonable_encoder

from lunch_planner.menu_catalog.persistence import set_menu_override
from lunch_planner.persistence.connection import get_db
from lunch_planner.persistence.schema import init_db
from lunch_planner.planner import readback as planner_readback
from lunch_planner.planner.models import MAKE_AT_HOME
from lunch_planner.planner.persistence import log_history
from lunch_planner.planner.readback import PlannerReadback, WeekPlannerReadback
from lunch_planner.school_menu.breakfast import NoBreakfast, Special, Unknown
from lunch_planner.school_menu.models import DayMenu, MenuItem, SchoolCafeConfig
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
    monkeypatch.setattr(
        planner_readback,
        "read_breakfast_specials",
        lambda dates, _path, *, live_fallback: dict.fromkeys(dates, NoBreakfast()),
    )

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


def test_week_planner_readback_reports_the_lunch_school_menu_configuration(monkeypatch, tmp_path):
    db_path = tmp_path / "week-config.db"
    init_db(db_path)
    config = SchoolCafeConfig("school-1")
    monkeypatch.setattr(planner_readback, "read_week_menu", lambda _ref, _path: WeekMenuRead([], config))
    monkeypatch.setattr(planner_readback, "_published_skylight_config", lambda: None)
    monkeypatch.setattr(
        planner_readback,
        "read_breakfast_specials",
        lambda dates, _path, *, live_fallback: dict.fromkeys(dates, NoBreakfast()),
    )

    payload = jsonable_encoder(WeekPlannerReadback.read(db_path, date(2026, 8, 12)).as_payload())

    assert payload["school_cfg"] == {
        "school_id": "school-1",
        "serving_line": "TD Lunch Elementary",
        "meal_type": "Lunch",
        "grade": "02",
        "breakfast_serving_line": "Breakfast - ELE",
    }


def test_week_planner_readback_maps_each_breakfast_special_result(monkeypatch, tmp_path):
    db_path = tmp_path / "week-breakfast.db"
    init_db(db_path)
    ref = date(2026, 8, 10)
    lunch_week = [
        DayMenu(date(2026, 8, 10), [MenuItem("Cheese Pizza", "LUNCH ENTREE")]),
        DayMenu(date(2026, 8, 11), [MenuItem("Turkey Hot Dog", "LUNCH ENTREE")]),
        DayMenu(date(2026, 8, 12), [MenuItem("Chicken Nuggets", "LUNCH ENTREE")]),
    ]
    monkeypatch.setattr(planner_readback, "read_week_menu", lambda _ref, _path: WeekMenuRead(lunch_week, None))
    monkeypatch.setattr(planner_readback, "_published_skylight_config", lambda: None)
    reads = []

    def read_breakfast_specials(dates, _path, *, live_fallback):
        reads.append(live_fallback)
        return {
            date(2026, 8, 10): Special("French Toast Sticks"),
            date(2026, 8, 11): NoBreakfast(),
            date(2026, 8, 12): Unknown("RuntimeError: offline"),
        }

    monkeypatch.setattr(planner_readback, "read_breakfast_specials", read_breakfast_specials)

    week_payload = WeekPlannerReadback.read(db_path, ref).as_payload()["week"]

    assert [(day["date"], day["breakfast"]) for day in week_payload] == [
        ("2026-08-10", "French Toast Sticks"),
        ("2026-08-11", None),
        ("2026-08-12", None),
    ]
    assert reads == [True]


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
