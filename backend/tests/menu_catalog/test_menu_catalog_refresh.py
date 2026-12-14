"""Behavior tests for the deep Menu Catalog Refresh interface."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest
from conftest import InMemorySchoolMenuSource
from in_memory_skylight import TEST_CREDENTIALS, InMemorySkylightAdapter, InMemorySkylightConnection

from lunch_planner.menu_catalog import refresh as menu_catalog_refresh
from lunch_planner.menu_catalog.persistence import fetch_recent_sync_attempts, log_sync_attempt
from lunch_planner.menu_catalog.readback import MenuCatalogReadback
from lunch_planner.menu_catalog.refresh import MenuCatalogRefresh, MenuCatalogRefreshResult
from lunch_planner.persistence.connection import get_db
from lunch_planner.persistence.schema import init_db
from lunch_planner.publication import skylight_adapter
from lunch_planner.publication.breakfast_publisher import BreakfastDateOutcome, BreakfastPublicationSummary
from lunch_planner.publication.models import SCHOOL_BREAKFAST_MARKER
from lunch_planner.publication.skylight_adapter import PyskylightConnection
from lunch_planner.school_clock import SCHOOL_TIME_ZONE, FixedSchoolClock
from lunch_planner.school_menu.breakfast import BreakfastSpecials
from lunch_planner.school_menu.models import DayMenu, Meal, MenuItem, SchoolCafeConfig
from lunch_planner.school_menu.week_menu import WeekMenu
from tools import menu_refresh as menu_sync

REFERENCE = date(2026, 8, 12)
SUNDAY_AT_THREE = datetime(2026, 8, 30, 3, 5, tzinfo=SCHOOL_TIME_ZONE)
CLOCK = FixedSchoolClock(datetime(2026, 8, 12, 9, 0, tzinfo=SCHOOL_TIME_ZONE))


def _clock_at(*args: int) -> FixedSchoolClock:
    """A School Clock reading the given America/Chicago time."""
    return FixedSchoolClock(datetime(*args, tzinfo=SCHOOL_TIME_ZONE))
CONFIG = SchoolCafeConfig("school-1")


def _source(config: SchoolCafeConfig | None = CONFIG) -> InMemorySchoolMenuSource:
    """Serve one lunch and one breakfast entree on each Monday the refresh tests reach."""
    source = InMemorySchoolMenuSource(config)
    for monday in (date(2026, 8, 10) + timedelta(weeks=offset) for offset in range(7)):
        source.serve(Meal.LUNCH, DayMenu(monday, [MenuItem("CHEESE PIZZA", "LUNCH ENTREE")]))
        source.serve(Meal.BREAKFAST, DayMenu(monday, [MenuItem("FRENCH TOAST STICKS", "BREAKFAST ENTREE")]))
    return source


class _Breakfast:
    """Fake Breakfast Publication: every date gets the configured status, or publishing raises."""

    def __init__(self, outcomes: dict[int, BreakfastDateOutcome] | None = None, error: Exception | None = None):
        self.outcomes = outcomes or {}
        self.error = error
        self.published: list[list[date]] = []

    def publish(self, dates, adapter=None):
        self.published.append(list(dates))
        if self.error is not None:
            raise self.error
        return [
            self.outcomes.get(index, BreakfastDateOutcome(d.isoformat(), "updated")) for index, d in enumerate(dates)
        ]


def test_refresh_collects_all_weeks_before_one_store_and_one_log(monkeypatch, tmp_path) -> None:
    events: list[str] = []
    source = _source()

    def store(weeks, _fetched_at, db_path):
        events.append("store")
        assert db_path == tmp_path / "catalog.db"
        assert len(weeks) == menu_catalog_refresh.REFRESH_WEEKS
        return sum(len(items) for _, items in weeks)

    def log(_db_path, result):
        events.append(f"log:{result.status}")

    monkeypatch.setattr(menu_catalog_refresh.db, "store_menu_items", store)
    monkeypatch.setattr(menu_catalog_refresh.db, "log_sync_attempt", log)

    result = MenuCatalogRefresh(tmp_path / "catalog.db", source, _Breakfast(), CLOCK).refresh(REFERENCE)

    assert result.status == "refreshed"
    assert result.succeeded is True
    assert source.fetches == [
        (Meal.LUNCH, date(2026, 8, 10)),
        (Meal.BREAKFAST, date(2026, 8, 10)),
        (Meal.LUNCH, date(2026, 8, 17)),
        (Meal.BREAKFAST, date(2026, 8, 17)),
        (Meal.LUNCH, date(2026, 8, 24)),
        (Meal.BREAKFAST, date(2026, 8, 24)),
        (Meal.LUNCH, date(2026, 8, 31)),
        (Meal.BREAKFAST, date(2026, 8, 31)),
    ]
    assert events == ["store", "log:refreshed"]


def test_failed_refresh_returns_and_logs_one_typed_outcome(monkeypatch, tmp_path) -> None:
    source = _source()
    source.fail(RuntimeError("offline"))
    logged: list[MenuCatalogRefreshResult] = []
    monkeypatch.setattr(menu_catalog_refresh.db, "log_sync_attempt", lambda _path, result: logged.append(result))

    result = MenuCatalogRefresh(tmp_path / "catalog.db", source, _Breakfast(), CLOCK).refresh(REFERENCE)

    assert result.status == "failed"
    assert result.error == "RuntimeError: offline"
    assert logged == [result]


def test_failed_breakfast_fetch_fails_the_refresh(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)
    source = _source()
    source.fail(RuntimeError("no breakfast"), Meal.BREAKFAST)
    breakfast = _Breakfast()

    result = MenuCatalogRefresh(db_path, source, breakfast, CLOCK).refresh(REFERENCE)

    assert result.status == "failed"
    assert result.error == "RuntimeError: no breakfast"
    assert breakfast.published == []
    assert [attempt["error"] for attempt in fetch_recent_sync_attempts(db_path)] == ["RuntimeError: no breakfast"]


def test_unconfigured_refresh_is_not_an_attempt(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(
        menu_catalog_refresh.db,
        "log_sync_attempt",
        lambda _path, _result: (_ for _ in ()).throw(AssertionError("must not log")),
    )

    result = MenuCatalogRefresh(tmp_path / "catalog.db", _source(None), _Breakfast(), CLOCK).refresh(REFERENCE)

    assert result.status == "not_configured"
    assert result.succeeded is False


def test_schedule_returns_not_due_without_loading_the_source(tmp_path) -> None:
    source = _source()
    refresh = MenuCatalogRefresh(tmp_path / "catalog.db", source, _Breakfast(), _clock_at(2026, 8, 31, 4, 0))

    result = refresh.run_if_due()

    assert result.status == "not_due"
    assert source.fetches == []


def test_schedule_refreshes_on_a_weekday_at_three(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)

    result = MenuCatalogRefresh(db_path, _source(), _Breakfast(), _clock_at(2026, 9, 2, 3, 5)).run_if_due()

    assert result.status == "refreshed"
    assert result.weeks_covered == ("2026-08-31", "2026-09-07", "2026-09-14", "2026-09-21")


def test_an_evening_manual_refresh_does_not_suppress_the_next_scheduled_refresh(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)
    clock = _clock_at(2026, 8, 11, 21, 0)  # 02:00 the next day in UTC
    breakfast = _Breakfast()
    refresh = MenuCatalogRefresh(db_path, _source(), breakfast, clock)

    manual = refresh.refresh()
    clock.set(datetime(2026, 8, 12, 3, 5, tzinfo=SCHOOL_TIME_ZONE))
    scheduled = refresh.run_if_due()

    assert manual.status == "refreshed"
    assert [a["attempted_at"] for a in fetch_recent_sync_attempts(db_path)][-1] == "2026-08-11T21:00:00-05:00"
    assert scheduled.status == "refreshed"
    assert scheduled.attempted_at == datetime(2026, 8, 12, 3, 5, tzinfo=SCHOOL_TIME_ZONE)
    assert len(breakfast.published) == 2
    assert refresh.run_if_due().status == "already_attempted"


def test_schedule_skips_a_day_that_already_has_an_attempt(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)
    log_sync_attempt(
        db_path,
        MenuCatalogRefreshResult(SUNDAY_AT_THREE, "refreshed", "done", weeks_fetched=4),
    )

    result = MenuCatalogRefresh(db_path, _source(), _Breakfast(), FixedSchoolClock(SUNDAY_AT_THREE)).run_if_due()

    assert result.status == "already_attempted"


def test_schedule_reckons_the_school_clock_in_central_time(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)
    eight_utc = FixedSchoolClock(datetime(2026, 8, 30, 8, 5, tzinfo=UTC))

    result = MenuCatalogRefresh(db_path, _source(None), _Breakfast(), eight_utc).run_if_due()

    assert result.status == "not_configured"


def test_schedule_runs_the_same_refresh_workflow_when_due(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)
    source = _source()

    result = MenuCatalogRefresh(db_path, source, _Breakfast(), FixedSchoolClock(SUNDAY_AT_THREE)).run_if_due()

    assert result.status == "refreshed"
    assert len(source.fetches) == menu_catalog_refresh.REFRESH_WEEKS * 2
    assert len(fetch_recent_sync_attempts(db_path)) == 1


def test_refresh_stores_and_links_breakfast_items_in_database(tmp_path) -> None:
    from lunch_planner.menu_catalog.persistence import fetch_menu_items, fetch_unique_menu_items

    db_path = tmp_path / "catalog.db"
    init_db(db_path)
    source = _source()

    result = MenuCatalogRefresh(db_path, source, _Breakfast(), CLOCK).refresh(REFERENCE)

    assert result.status == "refreshed"
    assert result.items_stored == 8  # 4 weeks * (1 lunch + 1 breakfast)

    items = fetch_menu_items(db_path)
    categories = {item["category"] for item in items}
    assert categories == {"LUNCH ENTREE", "BREAKFAST ENTREE"}

    descriptions = {item["description"] for item in items}
    assert "CHEESE PIZZA" in descriptions
    assert "FRENCH TOAST STICKS" in descriptions

    unique = fetch_unique_menu_items(db_path)
    unique_descs = {item["description"]: item["category"] for item in unique}
    assert unique_descs["CHEESE PIZZA"] == "LUNCH ENTREE"
    assert unique_descs["FRENCH TOAST STICKS"] == "BREAKFAST ENTREE"


def test_schedule_reports_failed_outcomes_and_stops_on_cancellation(monkeypatch, tmp_path) -> None:
    refresh = MenuCatalogRefresh(tmp_path / "catalog.db", _source(), _Breakfast(), CLOCK)
    failures: list[str] = []
    sleeps = 0

    async def sleep(_delay: float) -> None:
        nonlocal sleeps
        sleeps += 1
        if sleeps > 1:
            raise asyncio.CancelledError

    monkeypatch.setattr(menu_catalog_refresh.asyncio, "sleep", sleep)
    monkeypatch.setattr(
        refresh,
        "run_if_due",
        lambda: MenuCatalogRefreshResult(CLOCK.now(), "failed", "offline"),
    )

    asyncio.run(refresh.run_schedule(failures.append))

    assert failures == ["Scheduled Menu Catalog Refresh failed: offline"]


def test_schedule_warns_when_a_successful_refresh_has_failed_breakfast_dates(monkeypatch, tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)
    breakfast = _Breakfast({0: BreakfastDateOutcome("2026-08-31", "failed", message="Skylight down")})
    refresh = MenuCatalogRefresh(db_path, _source(), breakfast, FixedSchoolClock(SUNDAY_AT_THREE))
    failures: list[str] = []
    sleeps = 0

    async def sleep(_delay: float) -> None:
        nonlocal sleeps
        sleeps += 1
        if sleeps > 1:
            raise asyncio.CancelledError

    monkeypatch.setattr(menu_catalog_refresh.asyncio, "sleep", sleep)

    asyncio.run(refresh.run_schedule(failures.append))

    assert failures == ["Scheduled Menu Catalog Refresh succeeded; Breakfast: 19 updated, 1 failed (Skylight down)"]


def test_schedule_does_not_warn_when_every_breakfast_date_publishes(monkeypatch, tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)
    refresh = MenuCatalogRefresh(db_path, _source(), _Breakfast(), FixedSchoolClock(SUNDAY_AT_THREE))
    failures: list[str] = []
    sleeps = 0

    async def sleep(_delay: float) -> None:
        nonlocal sleeps
        sleeps += 1
        if sleeps > 1:
            raise asyncio.CancelledError

    monkeypatch.setattr(menu_catalog_refresh.asyncio, "sleep", sleep)

    asyncio.run(refresh.run_schedule(failures.append))

    assert failures == []
    assert fetch_recent_sync_attempts(db_path)[0]["breakfast_summary"] == "Breakfast: 20 updated"


class _Composition:
    """The production composition's refresh factory, replaced for the command-line tests."""

    def __init__(self, refresh) -> None:
        self.refresh_factory = lambda _db_path: refresh


def test_command_line_adapter_projects_not_configured_outcome(monkeypatch, capsys) -> None:
    outcome = MenuCatalogRefreshResult(datetime(2026, 8, 25, 18), "not_configured", "SCHOOL_ID not set")

    class Refresh:
        def refresh(self):
            return outcome

    monkeypatch.setattr(menu_sync, "compose_production", lambda: _Composition(Refresh()))

    exit_code = menu_sync.main([])

    assert exit_code == 2
    assert capsys.readouterr().err == "SCHOOL_ID not set\n"


def test_command_line_adapter_prints_the_breakfast_publication_summary(monkeypatch, capsys) -> None:
    outcome = MenuCatalogRefreshResult(
        datetime(2026, 8, 25, 18),
        "refreshed",
        "Synced 20 items across 4 weeks.",
        breakfast=BreakfastPublicationSummary(updated=20),
    )

    class Refresh:
        def refresh(self):
            return outcome

    monkeypatch.setattr(menu_sync, "compose_production", lambda: _Composition(Refresh()))

    exit_code = menu_sync.main([])

    assert exit_code == 0
    assert capsys.readouterr().out == "Synced 20 items across 4 weeks. Breakfast: 20 updated\n"


def test_sunday_schedule_covers_the_four_upcoming_school_weeks(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)

    result = MenuCatalogRefresh(db_path, _source(), _Breakfast(), FixedSchoolClock(SUNDAY_AT_THREE)).run_if_due()

    assert result.weeks_covered == ("2026-08-31", "2026-09-07", "2026-09-14", "2026-09-21")


def test_refresh_publishes_breakfast_for_every_refreshed_date_and_summarizes_it(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)
    breakfast = _Breakfast(
        {
            0: BreakfastDateOutcome("2026-08-10", "failed", message="Could not list recipes: boom"),
            1: BreakfastDateOutcome("2026-08-11", "skipped"),
            2: BreakfastDateOutcome("2026-08-12", "failed", message="second error"),
        }
    )

    result = MenuCatalogRefresh(db_path, _source(), breakfast, CLOCK).refresh(REFERENCE)

    assert result.status == "refreshed"
    assert len(breakfast.published) == 1
    assert len(breakfast.published[0]) == 20  # 4 weeks * 5 school days
    assert result.breakfast == BreakfastPublicationSummary(
        updated=17, skipped=1, failed=2, first_error="Could not list recipes: boom"
    )
    assert result.breakfast.message == "Breakfast: 17 updated, 1 skipped, 2 failed (Could not list recipes: boom)"
    assert fetch_recent_sync_attempts(db_path)[0]["succeeded"]


def test_breakfast_publication_that_raises_leaves_the_refresh_refreshed(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)

    result = MenuCatalogRefresh(db_path, _source(), _Breakfast(error=RuntimeError("Skylight down")), CLOCK).refresh(
        REFERENCE
    )

    assert result.status == "refreshed"
    assert result.breakfast == BreakfastPublicationSummary(failed=20, first_error="RuntimeError: Skylight down")


def test_failed_refresh_does_not_publish_breakfast(tmp_path) -> None:
    source = _source()
    source.fail(RuntimeError("offline"))
    breakfast = _Breakfast()

    result = MenuCatalogRefresh(tmp_path / "catalog.db", source, breakfast, CLOCK).refresh(REFERENCE)

    assert result.status == "failed"
    assert result.breakfast is None
    assert breakfast.published == []


def _standard_refresh(db_path, *, configured: bool, adapter=None, source=None):
    """The standard factory over an offline School Menu Source and Skylight Connection."""
    credentials = TEST_CREDENTIALS if configured else replace(TEST_CREDENTIALS, password="")
    skylight = InMemorySkylightConnection(adapter, credentials=credentials)
    source = source or _source()
    return menu_catalog_refresh.standard_menu_catalog_refresh(
        db_path, source, skylight, BreakfastSpecials(WeekMenu(source)), CLOCK
    )


def test_standard_refresh_attaches_breakfast_publication(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)
    skylight = InMemorySkylightAdapter()

    result = _standard_refresh(db_path, configured=True, adapter=skylight).refresh(REFERENCE)

    assert result.status == "refreshed"
    assert result.breakfast == BreakfastPublicationSummary(published=4, skipped=16)
    assert len(skylight.sittings) == 4
    assert all(s.category_id == "cat-breakfast" for s in skylight.sittings)
    assert all(s.notes == SCHOOL_BREAKFAST_MARKER for s in skylight.sittings)
    assert skylight.summaries() == ["French Toast Sticks"] * 4


def test_standard_refresh_breakfast_publication_adds_no_school_menu_source_fetch(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)
    source = _source()

    result = _standard_refresh(db_path, configured=True, source=source).refresh(REFERENCE)

    assert result.breakfast == BreakfastPublicationSummary(published=4, skipped=16)
    assert len(source.fetches) == 2 * menu_catalog_refresh.REFRESH_WEEKS
    assert {reference for _, reference in source.fetches} == {
        date(2026, 8, 10) + timedelta(weeks=week) for week in range(menu_catalog_refresh.REFRESH_WEEKS)
    }


def test_standard_refresh_reports_a_weekday_without_breakfast_even_if_the_source_then_fails(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)
    source = _source()
    refresh_fetches = 2 * menu_catalog_refresh.REFRESH_WEEKS
    fetch_week = source.fetch_week

    def fail_after_the_refresh_reads(config, meal, reference):
        if len(source.fetches) >= refresh_fetches:
            raise RuntimeError("SchoolCafé went away between the refresh and Breakfast Publication")
        return fetch_week(config, meal, reference)

    source.fetch_week = fail_after_the_refresh_reads

    result = _standard_refresh(db_path, configured=True, source=source).refresh(REFERENCE)

    assert result.status == "refreshed"
    assert result.breakfast == BreakfastPublicationSummary(published=4, skipped=16)


def test_standard_refresh_without_skylight_credentials_skips_every_date(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)

    result = _standard_refresh(db_path, configured=False).refresh(REFERENCE)

    assert result.status == "refreshed"
    assert result.breakfast == BreakfastPublicationSummary(skipped=20, skip_reason="Skylight not configured")
    assert result.breakfast.first_error is None
    assert result.breakfast.message == "Breakfast: 20 skipped (Skylight not configured)"


@pytest.mark.parametrize("missing", ["SKYLIGHT_EMAIL", "SKYLIGHT_PASSWORD", "SKYLIGHT_FRAME_ID"])
def test_standard_refresh_with_an_incomplete_skylight_setup_skips_every_date(monkeypatch, tmp_path, missing) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)
    monkeypatch.setattr(skylight_adapter, "_env_loaded", True)
    monkeypatch.setenv("SKYLIGHT_EMAIL", "parent@example.com")
    monkeypatch.setenv("SKYLIGHT_PASSWORD", "secret")
    monkeypatch.setenv("SKYLIGHT_FRAME_ID", "frame-1")
    monkeypatch.setenv(missing, "")

    source = _source()
    refresh = menu_catalog_refresh.standard_menu_catalog_refresh(
        db_path, source, PyskylightConnection(), BreakfastSpecials(WeekMenu(source)), CLOCK
    )

    result = refresh.refresh(REFERENCE)

    assert result.breakfast is not None
    assert result.breakfast.message == "Breakfast: 20 skipped (Skylight not configured)"


def test_refresh_history_keeps_the_breakfast_publication_summary(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)
    breakfast = _Breakfast({0: BreakfastDateOutcome("2026-08-10", "failed", message="Skylight down")})

    MenuCatalogRefresh(db_path, _source(), breakfast, CLOCK).refresh(REFERENCE)

    attempts = MenuCatalogReadback.read(db_path).attempts
    assert [attempt["breakfast_summary"] for attempt in attempts] == [
        "Breakfast: 19 updated, 1 failed (Skylight down)"
    ]


def test_refresh_history_from_before_breakfast_summaries_upgrades_and_reads_none(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    with get_db(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE menu_sync_log (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                attempted_at    TEXT NOT NULL,
                succeeded       INTEGER NOT NULL,
                weeks_fetched   INTEGER NOT NULL DEFAULT 0,
                items_stored    INTEGER NOT NULL DEFAULT 0,
                weeks_covered   TEXT NOT NULL DEFAULT '[]',
                error           TEXT
            );
            INSERT INTO menu_sync_log (attempted_at, succeeded, weeks_fetched, items_stored)
                VALUES ('2026-08-01T03:00:00', 1, 4, 8);
            """
        )

    init_db(db_path)
    MenuCatalogRefresh(db_path, _source(), _Breakfast(), _clock_at(2026, 8, 12, 3)).refresh(REFERENCE)

    readback = MenuCatalogReadback.read(db_path)
    assert [(a["attempted_at"], a["breakfast_summary"]) for a in readback.attempts] == [
        ("2026-08-12T03:00:00-05:00", "Breakfast: 20 updated"),
        ("2026-08-01T03:00:00", None),
    ]
