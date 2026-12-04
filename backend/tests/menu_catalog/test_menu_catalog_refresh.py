"""Behavior tests for the deep Menu Catalog Refresh interface."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime

from lunch_planner.menu_catalog import refresh as menu_catalog_refresh
from lunch_planner.menu_catalog.persistence import fetch_recent_sync_attempts, log_sync_attempt
from lunch_planner.menu_catalog.refresh import MenuCatalogRefresh, MenuCatalogRefreshResult
from lunch_planner.persistence.schema import init_db
from lunch_planner.school_menu.models import DayMenu, MenuItem, SchoolCafeConfig
from tools import menu_refresh as menu_sync

REFERENCE = date(2026, 8, 12)
SUNDAY_AT_THREE = datetime(2026, 8, 30, 3, 5)
CONFIG = SchoolCafeConfig("school-1")


class _Source:
    def __init__(self, config=CONFIG) -> None:
        self.current_config = config
        self.fetches: list[tuple[str, date]] = []
        self.error: Exception | None = None

    def config(self):
        return self.current_config

    def fetch_week(self, config, reference):
        self.fetches.append((config.meal_type, reference))
        if self.error is not None:
            raise self.error
        if config.meal_type == "Breakfast":
            return [DayMenu(reference, [MenuItem("FRENCH TOAST STICKS", "BREAKFAST ENTREE")])]
        return [DayMenu(reference, [MenuItem("CHEESE PIZZA", "LUNCH ENTREE")])]


def test_refresh_collects_all_weeks_before_one_store_and_one_log(monkeypatch, tmp_path) -> None:
    events: list[str] = []
    source = _Source()

    def store(weeks, db_path):
        events.append("store")
        assert db_path == tmp_path / "catalog.db"
        assert len(weeks) == menu_catalog_refresh.REFRESH_WEEKS
        return sum(len(items) for _, items in weeks)

    def log(_db_path, result):
        events.append(f"log:{result.status}")

    monkeypatch.setattr(menu_catalog_refresh.db, "store_menu_items", store)
    monkeypatch.setattr(menu_catalog_refresh.db, "log_sync_attempt", log)

    result = MenuCatalogRefresh(tmp_path / "catalog.db", source).refresh(REFERENCE)

    assert result.status == "refreshed"
    assert result.succeeded is True
    assert source.fetches == [
        ("Lunch", date(2026, 8, 10)),
        ("Breakfast", date(2026, 8, 10)),
        ("Lunch", date(2026, 8, 17)),
        ("Breakfast", date(2026, 8, 17)),
        ("Lunch", date(2026, 8, 24)),
        ("Breakfast", date(2026, 8, 24)),
        ("Lunch", date(2026, 8, 31)),
        ("Breakfast", date(2026, 8, 31)),
    ]
    assert events == ["store", "log:refreshed"]


def test_failed_refresh_returns_and_logs_one_typed_outcome(monkeypatch, tmp_path) -> None:
    source = _Source()
    source.error = RuntimeError("offline")
    logged: list[MenuCatalogRefreshResult] = []
    monkeypatch.setattr(menu_catalog_refresh.db, "log_sync_attempt", lambda _path, result: logged.append(result))

    result = MenuCatalogRefresh(tmp_path / "catalog.db", source).refresh(REFERENCE)

    assert result.status == "failed"
    assert result.error == "RuntimeError: offline"
    assert logged == [result]


def test_unconfigured_refresh_is_not_an_attempt(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(
        menu_catalog_refresh.db,
        "log_sync_attempt",
        lambda _path, _result: (_ for _ in ()).throw(AssertionError("must not log")),
    )

    result = MenuCatalogRefresh(tmp_path / "catalog.db", _Source(config=None)).refresh(REFERENCE)

    assert result.status == "not_configured"
    assert result.succeeded is False


def test_schedule_returns_not_due_without_loading_the_source(tmp_path) -> None:
    source = _Source()
    refresh = MenuCatalogRefresh(tmp_path / "catalog.db", source)

    result = refresh.run_if_due(datetime(2026, 8, 31, 4, 0))

    assert result.status == "not_due"
    assert source.fetches == []


def test_schedule_refreshes_on_a_weekday_at_three(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)

    result = MenuCatalogRefresh(db_path, _Source()).run_if_due(datetime(2026, 9, 2, 3, 5))

    assert result.status == "refreshed"
    assert result.weeks_covered == ("2026-08-31", "2026-09-07", "2026-09-14", "2026-09-21")


def test_schedule_skips_a_day_that_already_has_an_attempt(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)
    log_sync_attempt(
        db_path,
        MenuCatalogRefreshResult(SUNDAY_AT_THREE, "refreshed", "done", weeks_fetched=4),
    )

    result = MenuCatalogRefresh(db_path, _Source()).run_if_due(SUNDAY_AT_THREE)

    assert result.status == "already_attempted"


def test_schedule_converts_aware_instants_to_central_time(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)

    result = MenuCatalogRefresh(db_path, _Source(config=None)).run_if_due(datetime(2026, 8, 30, 8, 5, tzinfo=UTC))

    assert result.status == "not_configured"


def test_schedule_runs_the_same_refresh_workflow_when_due(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)
    source = _Source()

    result = MenuCatalogRefresh(db_path, source).run_if_due(SUNDAY_AT_THREE)

    assert result.status == "refreshed"
    assert len(source.fetches) == menu_catalog_refresh.REFRESH_WEEKS * 2
    assert len(fetch_recent_sync_attempts(db_path)) == 1


def test_refresh_stores_and_links_breakfast_items_in_database(tmp_path) -> None:
    from lunch_planner.menu_catalog.persistence import fetch_menu_items, fetch_unique_menu_items

    db_path = tmp_path / "catalog.db"
    init_db(db_path)
    source = _Source()

    result = MenuCatalogRefresh(db_path, source).refresh(REFERENCE)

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
    refresh = MenuCatalogRefresh(tmp_path / "catalog.db", _Source())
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
        lambda _now: MenuCatalogRefreshResult(datetime.now(), "failed", "offline"),
    )

    asyncio.run(refresh.run_schedule(failures.append))

    assert failures == ["Scheduled Menu Catalog Refresh failed: offline"]


def test_command_line_adapter_projects_not_configured_outcome(monkeypatch, capsys) -> None:
    outcome = MenuCatalogRefreshResult(datetime(2026, 8, 25, 18), "not_configured", "SCHOOL_ID not set")

    class Refresh:
        def refresh(self):
            return outcome

    monkeypatch.setattr(menu_sync, "default_menu_catalog_refresh", lambda _db_path: Refresh())

    exit_code = menu_sync.main([])

    assert exit_code == 2
    assert capsys.readouterr().err == "SCHOOL_ID not set\n"


def test_refresh_invokes_on_refresh_callback_with_dates(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)
    source = _Source()
    refreshed_dates: list[list[date]] = []

    refresh = MenuCatalogRefresh(
        db_path,
        source,
        on_refresh=refreshed_dates.append,
    )
    result = refresh.refresh(REFERENCE)

    assert result.succeeded
    assert len(refreshed_dates) == 1
    # 4 weeks * 5 days = 20 school dates
    assert len(refreshed_dates[0]) == 20


def test_refresh_triggers_breakfast_publication_via_on_refresh(tmp_path) -> None:
    from conftest import FakeObj, FakeSkylightClient

    from lunch_planner.publication.breakfast_publisher import BreakfastPublisher
    from lunch_planner.publication.models import SCHOOL_BREAKFAST_MARKER
    from lunch_planner.publication.skylight_adapter import PyskylightAdapter

    db_path = tmp_path / "catalog.db"
    init_db(db_path)
    source = _Source()
    client = FakeSkylightClient()
    client.categories.append(FakeObj(id="cat-breakfast", label="Breakfast"))

    publisher = BreakfastPublisher(db_path, adapter_factory=lambda: PyskylightAdapter(client, "frame-1"))
    refresh = MenuCatalogRefresh(
        db_path,
        source,
        on_refresh=publisher.publish,
    )
    result = refresh.refresh(REFERENCE)

    assert result.succeeded
    breakfast_sittings = [s for s in client.sittings if s.meal_category_id == "cat-breakfast"]
    assert len(breakfast_sittings) > 0
    assert all(s.notes == SCHOOL_BREAKFAST_MARKER for s in breakfast_sittings)
    recipe = client.recipe_by_id(breakfast_sittings[0].meal_recipe_id)
    assert recipe is not None
    assert recipe.summary == "French Toast Sticks"


def test_sunday_schedule_covers_the_four_upcoming_school_weeks(tmp_path) -> None:
    db_path = tmp_path / "catalog.db"
    init_db(db_path)

    result = MenuCatalogRefresh(db_path, _Source()).run_if_due(SUNDAY_AT_THREE)

    assert result.weeks_covered == ("2026-08-31", "2026-09-07", "2026-09-14", "2026-09-21")
