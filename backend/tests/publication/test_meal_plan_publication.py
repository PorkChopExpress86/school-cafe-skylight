"""Behavior tests for the Meal-plan Publication interface."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from threading import Event

from in_memory_skylight import InMemorySkylightAdapter, StoredSitting
from school_time import CLOCK

from lunch_planner.persistence.connection import get_db
from lunch_planner.persistence.schema import init_db
from lunch_planner.planner.models import MAKE_AT_HOME
from lunch_planner.planner.selection_change import SelectionChange
from lunch_planner.publication.breakfast_publisher import BreakfastDateOutcome
from lunch_planner.publication.models import SkylightSitting
from lunch_planner.publication.publisher import MealPlanPublisher
from lunch_planner.school_menu.models import Meal


class RecordingBreakfastPublication:
    """Breakfast Publication seam that records each call and reports every date with one status."""

    def __init__(self, status: str = "published", error: Exception | None = None) -> None:
        self.status = status
        self.error = error
        self.calls: list[tuple[list[date], object]] = []

    def publish(self, dates, adapter=None) -> list[BreakfastDateOutcome]:
        self.calls.append((list(dates), adapter))
        if self.error is not None:
            raise self.error
        return [BreakfastDateOutcome(menu_date=value.isoformat(), status=self.status) for value in dates]


def _publisher(
    db_path: Path,
    adapter_factory: Callable[[], InMemorySkylightAdapter],
    breakfast: RecordingBreakfastPublication | None = None,
) -> MealPlanPublisher:
    return MealPlanPublisher(db_path, adapter_factory, breakfast or RecordingBreakfastPublication(), CLOCK)


class BlockingSkylightAdapter(InMemorySkylightAdapter):
    def __init__(self, started: Event, release: Event) -> None:
        super().__init__()
        self.started = started
        self.release = release

    def list_sittings(self, menu_date: str, category_id: str) -> list[SkylightSitting]:
        self.started.set()
        if not self.release.wait(timeout=5):
            raise RuntimeError("test timed out waiting to release publication")
        return super().list_sittings(menu_date, category_id)


def test_publication_publishes_one_date_through_one_interface(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)
    with get_db(db_path) as conn:
        parker_id = conn.execute("SELECT id FROM kids WHERE name = 'Parker'").fetchone()["id"]
        conn.execute(
            "INSERT INTO selections (kid_id, menu_date, selection) VALUES (?, ?, ?)",
            (parker_id, "2026-08-24", "Cheese Pizza"),
        )
        conn.commit()

    skylight = InMemorySkylightAdapter()
    publisher = _publisher(db_path, lambda: skylight)

    result = publisher.publish([date(2026, 8, 24)])

    assert result.date_outcomes[0].status == "published"
    assert [(o.kid_name, o.status) for o in result.date_outcomes[0].kid_outcomes] == [
        ("Parker", "published"),
        ("Kylee", "make_at_home"),
    ]
    assert skylight.summaries() == ["P- Cheese Pizza"]


def test_sitting_creation_failure_is_reported_for_one_kid(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)
    with get_db(db_path) as conn:
        parker_id = conn.execute("SELECT id FROM kids WHERE name = 'Parker'").fetchone()["id"]
        conn.execute(
            "INSERT INTO selections (kid_id, menu_date, selection) VALUES (?, ?, ?)",
            (parker_id, "2026-08-24", "Cheese Pizza"),
        )
        conn.commit()
    skylight = InMemorySkylightAdapter()
    skylight.fail("create_sitting", "P- Cheese Pizza")

    result = _publisher(db_path, lambda: skylight).publish([date(2026, 8, 24)])

    parker = result.date_outcomes[0].kid_outcomes[0]
    assert (result.date_outcomes[0].status, parker.status, parker.phase) == (
        "partial",
        "failed",
        "sitting_creation",
    )
    assert skylight.summaries() == []
    assert skylight.closed is True


def test_overlapping_publication_is_rejected_as_busy(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)
    started = Event()
    release = Event()
    first_skylight = BlockingSkylightAdapter(started, release)
    second_skylight = InMemorySkylightAdapter()

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(
            _publisher(db_path, lambda: first_skylight).publish,
            [date(2026, 8, 24)],
        )
        assert started.wait(timeout=2)
        overlapping = _publisher(db_path, lambda: second_skylight).publish([date(2026, 8, 24)])
        release.set()
        assert first.result(timeout=5).date_outcomes[0].status == "published"

    assert overlapping.date_outcomes[0].status == "busy"
    assert second_skylight.closed is False


def test_publication_replaces_exact_prefix_sittings_without_touching_family_entries(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)
    skylight = InMemorySkylightAdapter()
    skylight.seed("P- Old School Lunch", "2026-08-24")
    skylight.seed("Family Taco Night", "2026-08-24")

    result = _publisher(db_path, lambda: skylight).publish([date(2026, 8, 24)])

    assert result.date_outcomes[0].deleted == 1
    assert skylight.summaries() == ["Family Taco Night"]


def test_stored_sitting_identifier_proves_ownership_without_a_prefix(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)
    skylight = InMemorySkylightAdapter()
    skylight.seed("Legacy School Lunch", "2026-08-24")
    stored_sitting_id = str(skylight.sittings[0].id)
    with get_db(db_path) as conn:
        parker_id = conn.execute("SELECT id FROM kids WHERE name = 'Parker'").fetchone()["id"]
        conn.execute(
            """
            INSERT INTO selections (kid_id, menu_date, selection, sent_sitting_id)
            VALUES (?, ?, ?, ?)
            """,
            (parker_id, "2026-08-24", MAKE_AT_HOME, stored_sitting_id),
        )
        conn.commit()

    result = _publisher(db_path, lambda: skylight).publish([date(2026, 8, 24)])

    assert result.date_outcomes[0].deleted == 1
    assert skylight.summaries() == []


def test_removal_failure_blocks_new_sittings_for_that_date(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)
    with get_db(db_path) as conn:
        parker_id = conn.execute("SELECT id FROM kids WHERE name = 'Parker'").fetchone()["id"]
        conn.execute(
            "INSERT INTO selections (kid_id, menu_date, selection) VALUES (?, ?, ?)",
            (parker_id, "2026-08-24", "Cheese Pizza"),
        )
        conn.commit()

    skylight = InMemorySkylightAdapter()
    skylight.seed("P- Old School Lunch", "2026-08-24")
    skylight.fail("delete_sitting", str(skylight.sittings[0].id))

    result = _publisher(db_path, lambda: skylight).publish([date(2026, 8, 24)])

    assert result.date_outcomes[0].status == "blocked"
    assert result.date_outcomes[0].phase == "removal"
    assert skylight.summaries() == ["P- Old School Lunch"]


def test_removal_failure_clears_only_successfully_removed_sitting_state(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)
    skylight = InMemorySkylightAdapter()
    skylight.seed("P- Old School Lunch", "2026-08-24")
    parker_sitting_id = str(skylight.sittings[0].id)
    skylight.seed("K- Old School Lunch", "2026-08-24")
    kylee_sitting_id = str(skylight.sittings[1].id)
    skylight.fail("delete_sitting", kylee_sitting_id)

    with get_db(db_path) as conn:
        kids = {row["name"]: row["id"] for row in conn.execute("SELECT id, name FROM kids")}
        conn.executemany(
            """
            INSERT INTO selections (kid_id, menu_date, selection, sent_at, sent_sitting_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (kids["Parker"], "2026-08-24", "Cheese Pizza", "2026-08-23T12:00:00", parker_sitting_id),
                (kids["Kylee"], "2026-08-24", "Hot Dog", "2026-08-23T12:00:00", kylee_sitting_id),
            ],
        )
        conn.commit()

    result = _publisher(db_path, lambda: skylight).publish([date(2026, 8, 24)])

    assert (result.date_outcomes[0].status, result.date_outcomes[0].deleted) == ("blocked", 1)
    with get_db(db_path) as conn:
        rows = conn.execute(
            "SELECT kid_id, sent_at, sent_sitting_id FROM selections WHERE menu_date = ? ORDER BY kid_id",
            ("2026-08-24",),
        ).fetchall()
    assert [(row["sent_at"], row["sent_sitting_id"]) for row in rows] == [
        (None, None),
        ("2026-08-23T12:00:00", kylee_sitting_id),
    ]
    assert skylight.summaries() == ["K- Old School Lunch"]


def test_concurrent_selection_change_is_not_marked_published_by_a_stale_snapshot(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)
    skylight = InMemorySkylightAdapter()
    skylight.seed("P- Cheese Pizza", "2026-08-24")
    old_sitting_id = str(skylight.sittings[0].id)

    with get_db(db_path) as conn:
        parker_id = conn.execute("SELECT id FROM kids WHERE name = 'Parker'").fetchone()["id"]
        conn.execute(
            """
            INSERT INTO selections (kid_id, menu_date, selection, sent_at, sent_sitting_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (parker_id, "2026-08-24", "Cheese Pizza", "2026-08-23T12:00:00", old_sitting_id),
        )
        conn.commit()

    def change_selection_after_snapshot(menu_date: str) -> None:
        with get_db(db_path) as conn:
            conn.execute(
                """
                UPDATE selections
                SET selection = ?, sent_at = NULL, sent_sitting_id = NULL
                WHERE menu_date = ?
                """,
                ("Hot Dog", menu_date),
            )
            conn.commit()

    skylight.on_list_sittings = change_selection_after_snapshot
    result = _publisher(db_path, lambda: skylight).publish([date(2026, 8, 24)])

    outcome = result.date_outcomes[0]
    assert (outcome.status, outcome.kid_outcomes[0].status, outcome.kid_outcomes[0].phase) == (
        "partial",
        "failed",
        "concurrency",
    )
    with get_db(db_path) as conn:
        row = conn.execute(
            "SELECT selection, sent_at, sent_sitting_id FROM selections WHERE kid_id = ? AND menu_date = ?",
            (parker_id, "2026-08-24"),
        ).fetchone()
    assert dict(row) == {"selection": "Hot Dog", "sent_at": None, "sent_sitting_id": None}
    assert skylight.summaries() == ["P- Cheese Pizza"]


def test_discovery_failure_is_isolated_to_one_date(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)
    with get_db(db_path) as conn:
        parker_id = conn.execute("SELECT id FROM kids WHERE name = 'Parker'").fetchone()["id"]
        conn.executemany(
            "INSERT INTO selections (kid_id, menu_date, selection) VALUES (?, ?, ?)",
            [
                (parker_id, "2026-08-24", "Cheese Pizza"),
                (parker_id, "2026-08-25", "Hot Dog"),
            ],
        )
        conn.commit()

    skylight = InMemorySkylightAdapter()
    skylight.fail("list_sittings", "2026-08-24")

    result = _publisher(db_path, lambda: skylight).publish([date(2026, 8, 24), date(2026, 8, 25)])

    assert [(outcome.menu_date, outcome.status) for outcome in result.date_outcomes] == [
        ("2026-08-24", "blocked"),
        ("2026-08-25", "published"),
    ]
    assert skylight.summaries() == ["P- Hot Dog"]


def test_recipe_discovery_failure_blocks_every_requested_date(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)
    skylight = InMemorySkylightAdapter()
    skylight.fail("list_recipes")

    result = _publisher(db_path, lambda: skylight).publish([date(2026, 8, 24), date(2026, 8, 25)])

    assert [(outcome.status, outcome.phase) for outcome in result.date_outcomes] == [
        ("blocked", "discovery"),
        ("blocked", "discovery"),
    ]
    assert skylight.closed is True


def test_category_discovery_failure_returns_blocked_outcome(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)
    skylight = InMemorySkylightAdapter()
    skylight.fail("resolve_category_id", "lunch")

    result = _publisher(db_path, lambda: skylight).publish([date(2026, 8, 24)])

    assert (result.date_outcomes[0].status, result.date_outcomes[0].phase) == (
        "blocked",
        "discovery",
    )
    assert skylight.closed is True


def test_connection_failure_blocks_every_requested_date(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)

    def fail_to_connect():
        raise RuntimeError("simulated login failure")

    result = _publisher(db_path, fail_to_connect).publish([date(2026, 8, 24), date(2026, 8, 25)])

    assert [(outcome.status, outcome.phase) for outcome in result.date_outcomes] == [
        ("blocked", "connection"),
        ("blocked", "connection"),
    ]


def test_publication_uses_one_frozen_snapshot_for_all_requested_dates(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)
    with get_db(db_path) as conn:
        parker_id = conn.execute("SELECT id FROM kids WHERE name = 'Parker'").fetchone()["id"]
        conn.executemany(
            "INSERT INTO selections (kid_id, menu_date, selection) VALUES (?, ?, ?)",
            [
                (parker_id, "2026-08-24", "Cheese Pizza"),
                (parker_id, "2026-08-25", "Hot Dog"),
            ],
        )
        conn.commit()

    skylight = InMemorySkylightAdapter()
    changed = False

    def change_second_date_after_publication_starts(menu_date: str) -> None:
        nonlocal changed
        if menu_date != "2026-08-24" or changed:
            return
        changed = True
        with get_db(db_path) as conn:
            conn.execute(
                "UPDATE selections SET selection = 'Chicken Nuggets' WHERE kid_id = ? AND menu_date = '2026-08-25'",
                (parker_id,),
            )
            conn.commit()

    skylight.on_list_sittings = change_second_date_after_publication_starts

    result = _publisher(db_path, lambda: skylight).publish([date(2026, 8, 24), date(2026, 8, 25)])

    second_date = result.date_outcomes[1]
    parker = next(kid for kid in second_date.kid_outcomes if kid.kid_name == "Parker")
    assert parker.selection == "Hot Dog"
    assert skylight.summaries() == ["P- Cheese Pizza", "P- Hot Dog"]


def test_kid_creation_failure_produces_a_partial_date_outcome(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)
    with get_db(db_path) as conn:
        kids = {row["name"]: row["id"] for row in conn.execute("SELECT id, name FROM kids ORDER BY id").fetchall()}
        conn.executemany(
            "INSERT INTO selections (kid_id, menu_date, selection) VALUES (?, ?, ?)",
            [
                (kids["Parker"], "2026-08-24", "Cheese Pizza"),
                (kids["Kylee"], "2026-08-24", "Hot Dog"),
            ],
        )
        conn.commit()

    skylight = InMemorySkylightAdapter()
    skylight.fail("create_recipe", "K- Hot Dog")

    result = _publisher(db_path, lambda: skylight).publish([date(2026, 8, 24)])

    outcome = result.date_outcomes[0]
    assert outcome.status == "partial"
    assert [(kid.kid_name, kid.status, kid.phase) for kid in outcome.kid_outcomes] == [
        ("Parker", "published", None),
        ("Kylee", "failed", "recipe_creation"),
    ]
    assert skylight.summaries() == ["P- Cheese Pizza"]


OWNERSHIP_DATE = date(2026, 8, 24)


def _choose(db_path: Path, **selections: str) -> None:
    """Apply a Selection Change for each named Kid on the ownership test date."""
    with get_db(db_path) as conn:
        kid_ids = {row["name"]: row["id"] for row in conn.execute("SELECT id, name FROM kids")}
    for kid_name, selection in selections.items():
        SelectionChange(db_path, CLOCK).apply(kid_ids[kid_name.capitalize()], OWNERSHIP_DATE.isoformat(), selection)


def _publish_ownership_date(db_path: Path, skylight: InMemorySkylightAdapter):
    return _publisher(db_path, lambda: skylight).publish([OWNERSHIP_DATE]).date_outcomes[0]


def test_a_prefixed_sitting_in_another_meal_category_is_not_owned(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)
    skylight = InMemorySkylightAdapter()
    skylight.seed("P- Family Dinner Idea", OWNERSHIP_DATE.isoformat(), meal=Meal.BREAKFAST)
    _choose(db_path, parker="Cheese Pizza")

    outcome = _publish_ownership_date(db_path, skylight)

    assert outcome.deleted == 0
    assert skylight.summaries() == ["P- Cheese Pizza", "P- Family Dinner Idea"]


def test_republishing_replaces_every_kid_sitting_even_when_one_selection_changed(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)
    skylight = InMemorySkylightAdapter()
    _choose(db_path, parker="Cheese Pizza", kylee="Hot Dog")
    _publish_ownership_date(db_path, skylight)
    first_sitting_ids = {sitting.id for sitting in skylight.sittings}

    _choose(db_path, parker="Hot Dog")
    outcome = _publish_ownership_date(db_path, skylight)

    assert outcome.deleted == 2
    assert first_sitting_ids.isdisjoint(sitting.id for sitting in skylight.sittings)
    assert skylight.summaries() == ["K- Hot Dog", "P- Hot Dog"]


def test_make_at_home_removes_only_that_kids_sitting(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)
    skylight = InMemorySkylightAdapter()
    _choose(db_path, parker="Cheese Pizza", kylee="Hot Dog")
    _publish_ownership_date(db_path, skylight)

    _choose(db_path, parker=MAKE_AT_HOME)
    _publish_ownership_date(db_path, skylight)

    assert skylight.summaries() == ["K- Hot Dog"]


def test_a_sitting_naming_a_kid_without_the_exact_prefix_is_not_owned(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)
    skylight = InMemorySkylightAdapter()
    skylight.seed("Parker Homemade Pasta", OWNERSHIP_DATE.isoformat())
    _choose(db_path, parker=MAKE_AT_HOME, kylee=MAKE_AT_HOME)

    outcome = _publish_ownership_date(db_path, skylight)

    assert outcome.deleted == 0
    assert skylight.summaries() == ["Parker Homemade Pasta"]


def test_a_sitting_without_a_known_recipe_is_not_owned(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)
    skylight = InMemorySkylightAdapter()
    free_form = StoredSitting("free-form-1", OWNERSHIP_DATE.isoformat(), "cat-lunch", recipe_id="")
    skylight.sittings.append(free_form)
    _choose(db_path, parker=MAKE_AT_HOME, kylee=MAKE_AT_HOME)

    outcome = _publish_ownership_date(db_path, skylight)

    assert outcome.deleted == 0
    assert skylight.sittings == [free_form]


def test_every_duplicate_owned_sitting_is_removed_before_creating(tmp_path):
    db_path = tmp_path / "publication.db"
    init_db(db_path)
    skylight = InMemorySkylightAdapter()
    for summary in ("P- Cheese Pizza", "P- Cheese Pizza", "K- Hot Dog"):
        skylight.seed(summary, OWNERSHIP_DATE.isoformat())
    _choose(db_path, parker="Cheese Pizza", kylee="Hot Dog")

    outcome = _publish_ownership_date(db_path, skylight)

    assert outcome.deleted == 3
    assert skylight.summaries() == ["K- Hot Dog", "P- Cheese Pizza"]


def _seed_parker_pizza(db_path: Path) -> None:
    init_db(db_path)
    with get_db(db_path) as conn:
        parker_id = conn.execute("SELECT id FROM kids WHERE name = 'Parker'").fetchone()["id"]
        conn.executemany(
            "INSERT INTO selections (kid_id, menu_date, selection) VALUES (?, ?, ?)",
            [(parker_id, "2026-08-24", "Cheese Pizza"), (parker_id, "2026-08-25", "Cheese Pizza")],
        )
        conn.commit()


def test_breakfast_receives_the_claimed_dates_and_the_shared_skylight_session(tmp_path):
    db_path = tmp_path / "publication.db"
    _seed_parker_pizza(db_path)
    skylight = InMemorySkylightAdapter()
    breakfast = RecordingBreakfastPublication()

    result = _publisher(db_path, lambda: skylight, breakfast).publish([date(2026, 8, 24), date(2026, 8, 25)])

    assert breakfast.calls == [([date(2026, 8, 24), date(2026, 8, 25)], skylight)]
    assert [(o.menu_date, o.status) for o in result.breakfast_outcomes] == [
        ("2026-08-24", "published"),
        ("2026-08-25", "published"),
    ]
    assert skylight.closed is True


def test_breakfast_failure_leaves_the_selections_published(tmp_path):
    db_path = tmp_path / "publication.db"
    _seed_parker_pizza(db_path)
    skylight = InMemorySkylightAdapter()

    result = _publisher(db_path, lambda: skylight, RecordingBreakfastPublication(status="failed")).publish(
        [date(2026, 8, 24)]
    )

    assert result.ok is True
    assert [o.status for o in result.breakfast_outcomes] == ["failed"]


def test_breakfast_that_raises_is_reported_as_failed_dates(tmp_path):
    db_path = tmp_path / "publication.db"
    _seed_parker_pizza(db_path)
    skylight = InMemorySkylightAdapter()
    breakfast = RecordingBreakfastPublication(error=RuntimeError("menu unavailable"))

    result = _publisher(db_path, lambda: skylight, breakfast).publish([date(2026, 8, 24)])

    assert result.ok is True
    assert [(o.status, o.message) for o in result.breakfast_outcomes] == [
        ("failed", "Breakfast Publication failed: menu unavailable")
    ]
    assert skylight.closed is True


def test_breakfast_fails_without_a_skylight_session(tmp_path):
    db_path = tmp_path / "publication.db"
    _seed_parker_pizza(db_path)
    breakfast = RecordingBreakfastPublication()

    def fail_to_connect() -> InMemorySkylightAdapter:
        raise RuntimeError("offline")

    result = _publisher(db_path, fail_to_connect, breakfast).publish([date(2026, 8, 24)])

    assert breakfast.calls == []
    assert [(o.status, o.message) for o in result.breakfast_outcomes] == [
        ("failed", "Could not connect to Skylight: offline")
    ]
