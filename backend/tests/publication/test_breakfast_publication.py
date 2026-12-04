"""Offline tests for School Breakfast meal plan publication to Skylight."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from conftest import FakeObj, FakeSkylightClient

from lunch_planner.publication import breakfast_publisher
from lunch_planner.publication.breakfast_publisher import BreakfastDateOutcome, BreakfastPublisher
from lunch_planner.publication.models import SCHOOL_BREAKFAST_MARKER
from lunch_planner.publication.skylight_adapter import PyskylightAdapter
from lunch_planner.school_menu.breakfast import BreakfastSpecialResult, NoBreakfast, Special, Unknown

MENU_DATE = "2026-08-12"


@pytest.fixture
def client() -> FakeSkylightClient:
    client = FakeSkylightClient()
    client.categories.append(FakeObj(id="cat-breakfast", label="Breakfast"))
    return client


def _publish(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    client: FakeSkylightClient,
    result: BreakfastSpecialResult,
) -> BreakfastDateOutcome:
    db_path = tmp_path / "app.db"

    def read_breakfast_specials(dates, path, *, live_fallback):
        assert path == db_path
        assert live_fallback is True
        return dict.fromkeys(dates, result)

    monkeypatch.setattr(breakfast_publisher, "read_breakfast_specials", read_breakfast_specials)
    publisher = BreakfastPublisher(db_path, lambda: PyskylightAdapter(client, "frame-1"))
    [outcome] = publisher.publish([date.fromisoformat(MENU_DATE)])
    return outcome


def _owned(client: FakeSkylightClient) -> list[FakeObj]:
    return [s for s in client.sittings if s.notes == SCHOOL_BREAKFAST_MARKER]


def test_special_publishes_owned_breakfast_sitting_beside_family_entries(monkeypatch, tmp_path: Path, client):
    family_sitting = client.seed("Grandma's Waffles", category_id="cat-breakfast", notes="Family breakfast")

    outcome = _publish(monkeypatch, tmp_path, client, Special("French Toast Sticks"))

    assert outcome.status == "published"
    assert outcome.special == "French Toast Sticks"
    [sitting] = _owned(client)
    assert sitting.id == outcome.sitting_id
    assert sitting.meal_category_id == "cat-breakfast"
    assert sitting.dates == [MENU_DATE]
    recipe = client.recipe_by_id(sitting.meal_recipe_id)
    assert recipe is not None
    assert recipe.summary == "French Toast Sticks"
    assert any(s.id == family_sitting.id for s in client.sittings)


def test_special_updates_existing_owned_sitting_and_removes_duplicates(monkeypatch, tmp_path: Path, client):
    prior = client.seed("Old Breakfast Item", category_id="cat-breakfast", notes=SCHOOL_BREAKFAST_MARKER)
    duplicate = client.seed("Old Breakfast Item", category_id="cat-breakfast", notes=SCHOOL_BREAKFAST_MARKER)

    outcome = _publish(monkeypatch, tmp_path, client, Special("Breakfast Taco"))

    assert outcome.status == "updated"
    assert outcome.sitting_id == prior.id
    [sitting] = _owned(client)
    assert sitting.id == prior.id
    recipe = client.recipe_by_id(sitting.meal_recipe_id)
    assert recipe is not None
    assert recipe.summary == "Breakfast Taco"
    assert str(duplicate.id) in client.deleted_ids


def test_no_breakfast_removes_owned_sittings_and_leaves_family_entries(monkeypatch, tmp_path: Path, client):
    family_sitting = client.seed("Saturday Bagels", category_id="cat-breakfast")
    prior_owned = client.seed("Stale School Special", category_id="cat-breakfast", notes=SCHOOL_BREAKFAST_MARKER)

    outcome = _publish(monkeypatch, tmp_path, client, NoBreakfast())

    assert outcome.status == "removed"
    assert str(prior_owned.id) in client.deleted_ids
    assert family_sitting.id not in client.deleted_ids
    assert any(s.id == family_sitting.id for s in client.sittings)
    assert _owned(client) == []


def test_no_breakfast_without_owned_sitting_is_skipped(monkeypatch, tmp_path: Path, client):
    outcome = _publish(monkeypatch, tmp_path, client, NoBreakfast())

    assert outcome.status == "skipped"
    assert client.deleted_ids == []


def test_unknown_marks_date_failed_and_keeps_existing_owned_sitting(monkeypatch, tmp_path: Path, client):
    prior = client.seed("Existing Special", category_id="cat-breakfast", notes=SCHOOL_BREAKFAST_MARKER)

    outcome = _publish(monkeypatch, tmp_path, client, Unknown("HTTP 503 Service Unavailable"))

    assert outcome.status == "failed"
    assert "HTTP 503" in (outcome.message or "")
    assert client.deleted_ids == []
    assert _owned(client) == [prior]


def test_missing_breakfast_category_fails_every_date(monkeypatch, tmp_path: Path):
    outcome = _publish(monkeypatch, tmp_path, FakeSkylightClient(), Special("Waffles"))

    assert outcome.status == "failed"
    assert "Could not find a 'Breakfast' meal category" in (outcome.message or "")
