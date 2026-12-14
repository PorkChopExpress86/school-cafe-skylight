"""Offline tests for School Breakfast meal plan publication to Skylight."""

from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

import pytest
from in_memory_skylight import InMemorySkylightAdapter, InMemorySkylightConnection, StoredSitting

from lunch_planner.publication import breakfast_publisher
from lunch_planner.publication.breakfast_publisher import (
    BreakfastDateOutcome,
    BreakfastPublicationSummary,
    BreakfastPublisher,
)
from lunch_planner.publication.models import SCHOOL_BREAKFAST_MARKER
from lunch_planner.school_menu.breakfast import BreakfastSpecialResult, NoBreakfast, Special, Unknown
from lunch_planner.school_menu.models import Meal

MENU_DATE = "2026-08-12"


@pytest.fixture
def skylight() -> InMemorySkylightAdapter:
    return InMemorySkylightAdapter()


def _publish(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    skylight: InMemorySkylightAdapter,
    result: BreakfastSpecialResult,
) -> BreakfastDateOutcome:
    db_path = tmp_path / "app.db"

    def read_breakfast_specials(dates, path, *, live_fallback):
        assert path == db_path
        assert live_fallback is True
        return dict.fromkeys(dates, result)

    monkeypatch.setattr(breakfast_publisher, "read_breakfast_specials", read_breakfast_specials)
    publisher = BreakfastPublisher(db_path, InMemorySkylightConnection(skylight))
    [outcome] = publisher.publish([date.fromisoformat(MENU_DATE)])
    return outcome


def _owned(skylight: InMemorySkylightAdapter) -> list[StoredSitting]:
    return [s for s in skylight.sittings if s.notes == SCHOOL_BREAKFAST_MARKER]


def test_special_publishes_owned_breakfast_sitting_beside_family_entries(monkeypatch, tmp_path: Path, skylight):
    family_sitting = skylight.seed("Grandma's Waffles", MENU_DATE, meal=Meal.BREAKFAST, notes="Family breakfast")

    outcome = _publish(monkeypatch, tmp_path, skylight, Special("French Toast Sticks"))

    assert outcome.status == "published"
    assert outcome.special == "French Toast Sticks"
    [sitting] = _owned(skylight)
    assert sitting.id == outcome.sitting_id
    assert sitting.category_id == "cat-breakfast"
    assert sitting.menu_date == MENU_DATE
    assert skylight.summary_of(sitting) == "French Toast Sticks"
    assert family_sitting in skylight.sittings
    assert skylight.closed is True


def test_special_replaces_changed_owned_sitting_and_removes_duplicates(monkeypatch, tmp_path: Path, skylight):
    family_sitting = skylight.seed("Grandma's Waffles", MENU_DATE, meal=Meal.BREAKFAST, notes="Family breakfast")
    old = skylight.seed("Old Breakfast Item", MENU_DATE, meal=Meal.BREAKFAST, notes=SCHOOL_BREAKFAST_MARKER)
    skylight.seed("Old Breakfast Item", MENU_DATE, meal=Meal.BREAKFAST, notes=SCHOOL_BREAKFAST_MARKER)

    outcome = _publish(monkeypatch, tmp_path, skylight, Special("Breakfast Taco"))

    assert outcome.status == "updated"
    [sitting] = _owned(skylight)
    assert sitting.id == outcome.sitting_id
    assert sitting.id != old.id
    assert skylight.summary_of(sitting) == "Breakfast Taco"
    assert family_sitting in skylight.sittings


def test_failed_replacement_create_keeps_old_sitting_and_reports_failed(monkeypatch, tmp_path: Path, skylight):
    old = skylight.seed("Old Breakfast Item", MENU_DATE, meal=Meal.BREAKFAST, notes=SCHOOL_BREAKFAST_MARKER)
    skylight.fail("create_sitting")

    outcome = _publish(monkeypatch, tmp_path, skylight, Special("Breakfast Taco"))

    assert outcome.status == "failed"
    assert "Could not create the replacement sitting; kept the old sitting" in (outcome.message or "")
    assert "simulated create_sitting failure" in (outcome.message or "")
    summary = BreakfastPublicationSummary.of([outcome])
    assert summary.failed == 1
    assert "simulated create_sitting failure" in (summary.first_error or "")
    assert _owned(skylight) == [old]


def test_failed_delete_of_replaced_sitting_leaves_duplicate_that_next_run_removes(
    monkeypatch, tmp_path: Path, skylight, caplog
):
    old = skylight.seed("Old Breakfast Item", MENU_DATE, meal=Meal.BREAKFAST, notes=SCHOOL_BREAKFAST_MARKER)
    skylight.fail("delete_sitting", old.id)

    with caplog.at_level(logging.WARNING, logger=breakfast_publisher.__name__):
        first = _publish(monkeypatch, tmp_path, skylight, Special("Breakfast Taco"))

    assert first.status == "updated"
    assert any(old.id in record.getMessage() for record in caplog.records if record.levelno == logging.WARNING)
    assert sorted(skylight.summary_of(s) for s in _owned(skylight)) == ["Breakfast Taco", "Old Breakfast Item"]

    skylight.recover("delete_sitting", old.id)
    second = _publish(monkeypatch, tmp_path, skylight, Special("Breakfast Taco"))

    assert second.status == "updated"
    [sitting] = _owned(skylight)
    assert sitting.id == first.sitting_id == second.sitting_id
    assert skylight.summary_of(sitting) == "Breakfast Taco"


def test_matching_owned_sitting_is_left_alone(monkeypatch, tmp_path: Path, skylight):
    prior = skylight.seed("Breakfast Taco", MENU_DATE, meal=Meal.BREAKFAST, notes=SCHOOL_BREAKFAST_MARKER)

    outcome = _publish(monkeypatch, tmp_path, skylight, Special("Breakfast Taco"))

    assert outcome.status == "updated"
    assert outcome.sitting_id == prior.id
    assert skylight.sittings == [prior]


def test_failed_sitting_creation_reports_failed_date(monkeypatch, tmp_path: Path, skylight):
    skylight.fail("create_sitting")

    outcome = _publish(monkeypatch, tmp_path, skylight, Special("French Toast Sticks"))

    assert outcome.status == "failed"
    assert "Could not create sitting" in (outcome.message or "")
    assert _owned(skylight) == []


def test_no_breakfast_removes_owned_sittings_and_leaves_family_entries(monkeypatch, tmp_path: Path, skylight):
    family_sitting = skylight.seed("Saturday Bagels", MENU_DATE, meal=Meal.BREAKFAST)
    skylight.seed("Stale School Special", MENU_DATE, meal=Meal.BREAKFAST, notes=SCHOOL_BREAKFAST_MARKER)

    outcome = _publish(monkeypatch, tmp_path, skylight, NoBreakfast())

    assert outcome.status == "removed"
    assert skylight.sittings == [family_sitting]


def test_no_breakfast_without_owned_sitting_is_skipped(monkeypatch, tmp_path: Path, skylight):
    family_sitting = skylight.seed("Saturday Bagels", MENU_DATE, meal=Meal.BREAKFAST)

    outcome = _publish(monkeypatch, tmp_path, skylight, NoBreakfast())

    assert outcome.status == "skipped"
    assert skylight.sittings == [family_sitting]


def test_unknown_marks_date_failed_and_keeps_existing_owned_sitting(monkeypatch, tmp_path: Path, skylight):
    prior = skylight.seed("Existing Special", MENU_DATE, meal=Meal.BREAKFAST, notes=SCHOOL_BREAKFAST_MARKER)

    outcome = _publish(monkeypatch, tmp_path, skylight, Unknown("HTTP 503 Service Unavailable"))

    assert outcome.status == "failed"
    assert "HTTP 503" in (outcome.message or "")
    assert skylight.sittings == [prior]


def test_missing_breakfast_category_fails_every_date(monkeypatch, tmp_path: Path, skylight):
    del skylight.categories["Breakfast"]

    outcome = _publish(monkeypatch, tmp_path, skylight, Special("Waffles"))

    assert outcome.status == "failed"
    assert "Could not find a 'Breakfast' meal category" in (outcome.message or "")
    assert skylight.sittings == []
