"""Offline tests for School Breakfast meal plan publication to Skylight."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from conftest import FakeObj, FakeSkylightClient

from lunch_planner.menu_catalog import persistence as catalog_db
from lunch_planner.persistence.schema import init_db
from lunch_planner.publication.breakfast_publisher import BreakfastPublisher
from lunch_planner.publication.models import SCHOOL_BREAKFAST_MARKER
from lunch_planner.publication.skylight_adapter import PyskylightAdapter


def _seed_breakfast_items(db_path: Path, menu_date: str, items: list[str]) -> None:
    init_db(db_path)
    d = date.fromisoformat(menu_date)
    catalog_items = [(d, desc, "BREAKFAST ENTREE") for desc in items]
    catalog_db.store_menu_items([(d, catalog_items)], db_path)


def test_publishes_breakfast_special_to_skylight(tmp_path: Path):
    db_path = tmp_path / "app.db"
    menu_date = "2026-08-12"
    _seed_breakfast_items(db_path, menu_date, ["FRENCH TOAST STICKS", "YOGURT & GRANOLA"])

    client = FakeSkylightClient()
    client.categories.append(FakeObj(id="cat-breakfast", label="Breakfast"))

    publisher = BreakfastPublisher(db_path, lambda: PyskylightAdapter(client, "frame-1"))
    publisher.publish([date.fromisoformat(menu_date)])

    assert len(client.sittings) == 1
    sitting = client.sittings[0]
    assert sitting.meal_category_id == "cat-breakfast"
    assert sitting.notes == SCHOOL_BREAKFAST_MARKER
    assert sitting.dates == [menu_date]

    recipe = client.recipe_by_id(sitting.meal_recipe_id)
    assert recipe is not None
    assert recipe.summary == "French Toast Sticks"


def test_preserves_custom_family_breakfast_entries(tmp_path: Path):
    db_path = tmp_path / "app.db"
    menu_date = "2026-08-12"
    _seed_breakfast_items(db_path, menu_date, ["MINI PANCAKES"])

    client = FakeSkylightClient()
    client.categories.append(FakeObj(id="cat-breakfast", label="Breakfast"))

    family_sitting = client.seed(
        "Grandma's Waffles",
        category_id="cat-breakfast",
        notes="Family breakfast",
        menu_date=menu_date,
    )

    publisher = BreakfastPublisher(db_path, lambda: PyskylightAdapter(client, "frame-1"))
    publisher.publish([date.fromisoformat(menu_date)])

    # Both family sitting and school breakfast sitting must be present
    assert family_sitting.id not in client.deleted_ids
    assert any(s.id == family_sitting.id for s in client.sittings)
    school_sittings = [s for s in client.sittings if s.notes == SCHOOL_BREAKFAST_MARKER]
    assert len(school_sittings) == 1
    assert school_sittings[0].meal_category_id == "cat-breakfast"
    recipe = client.recipe_by_id(school_sittings[0].meal_recipe_id)
    assert recipe is not None
    assert recipe.summary == "Mini Pancakes"


def test_updates_existing_owned_breakfast_sitting_when_menu_changes(tmp_path: Path):
    db_path = tmp_path / "app.db"
    menu_date = "2026-08-12"
    _seed_breakfast_items(db_path, menu_date, ["BREAKFAST TACO"])

    client = FakeSkylightClient()
    client.categories.append(FakeObj(id="cat-breakfast", label="Breakfast"))

    prior_sitting = client.seed(
        "Old Breakfast Item",
        category_id="cat-breakfast",
        notes=SCHOOL_BREAKFAST_MARKER,
        menu_date=menu_date,
    )

    publisher = BreakfastPublisher(db_path, lambda: PyskylightAdapter(client, "frame-1"))
    publisher.publish([date.fromisoformat(menu_date)])

    school_sittings = [s for s in client.sittings if s.notes == SCHOOL_BREAKFAST_MARKER]
    assert len(school_sittings) == 1
    assert school_sittings[0].id == prior_sitting.id
    recipe = client.recipe_by_id(school_sittings[0].meal_recipe_id)
    assert recipe is not None
    assert recipe.summary == "Breakfast Taco"


def test_removes_owned_breakfast_on_non_school_day_while_leaving_family_intact(tmp_path: Path):
    db_path = tmp_path / "app.db"
    init_db(db_path)
    menu_date = "2026-08-15"  # Saturday / non-school day (no items seeded)

    client = FakeSkylightClient()
    client.categories.append(FakeObj(id="cat-breakfast", label="Breakfast"))

    family_sitting = client.seed(
        "Saturday Bagels",
        category_id="cat-breakfast",
        notes="",
        menu_date=menu_date,
    )
    prior_owned = client.seed(
        "Stale School Special",
        category_id="cat-breakfast",
        notes=SCHOOL_BREAKFAST_MARKER,
        menu_date=menu_date,
    )

    publisher = BreakfastPublisher(db_path, lambda: PyskylightAdapter(client, "frame-1"))
    publisher.publish([date.fromisoformat(menu_date)])

    assert str(prior_owned.id) in client.deleted_ids
    assert family_sitting.id not in client.deleted_ids
    assert any(s.id == family_sitting.id for s in client.sittings)
    assert not any(s.notes == SCHOOL_BREAKFAST_MARKER for s in client.sittings)


def test_deduplicates_multiple_owned_breakfast_sittings(tmp_path: Path):
    db_path = tmp_path / "app.db"
    menu_date = "2026-08-12"
    _seed_breakfast_items(db_path, menu_date, ["WAFFLES"])

    client = FakeSkylightClient()
    client.categories.append(FakeObj(id="cat-breakfast", label="Breakfast"))

    client.seed("Waffles", category_id="cat-breakfast", notes=SCHOOL_BREAKFAST_MARKER, menu_date=menu_date)
    dup2 = client.seed("Waffles", category_id="cat-breakfast", notes=SCHOOL_BREAKFAST_MARKER, menu_date=menu_date)

    publisher = BreakfastPublisher(db_path, lambda: PyskylightAdapter(client, "frame-1"))
    publisher.publish([date.fromisoformat(menu_date)])

    school_sittings = [s for s in client.sittings if s.notes == SCHOOL_BREAKFAST_MARKER]
    assert len(school_sittings) == 1
    assert str(dup2.id) in client.deleted_ids


def test_applies_display_override_to_breakfast_special(tmp_path: Path):
    from lunch_planner.menu_catalog.persistence import set_menu_override

    db_path = tmp_path / "app.db"
    menu_date = "2026-08-12"
    _seed_breakfast_items(db_path, menu_date, ["FRENCH TOAST STICKS"])
    set_menu_override("FRENCH TOAST STICKS", "Cinnamon French Toast", db_path)

    client = FakeSkylightClient()
    client.categories.append(FakeObj(id="cat-breakfast", label="Breakfast"))

    publisher = BreakfastPublisher(db_path, lambda: PyskylightAdapter(client, "frame-1"))
    publisher.publish([date.fromisoformat(menu_date)])

    sitting = client.sittings[0]
    recipe = client.recipe_by_id(sitting.meal_recipe_id)
    assert recipe is not None
    assert recipe.summary == "Cinnamon French Toast"


def test_handles_missing_breakfast_category_gracefully(tmp_path: Path):
    db_path = tmp_path / "app.db"
    init_db(db_path)
    menu_date = "2026-08-12"

    client = FakeSkylightClient()  # Only has Lunch and Dinner, no Breakfast

    publisher = BreakfastPublisher(db_path, lambda: PyskylightAdapter(client, "frame-1"))
    outcomes = publisher.publish([date.fromisoformat(menu_date)])

    assert len(outcomes) == 1
    assert outcomes[0].status == "failed"
    assert "Could not find a 'Breakfast' meal category" in (outcomes[0].message or "")


def test_network_or_fetch_error_preserves_existing_owned_sitting_and_marks_failed(monkeypatch, tmp_path: Path):
    from lunch_planner.publication import breakfast_publisher
    from lunch_planner.school_menu.week_menu import WeekMenuRead

    db_path = tmp_path / "app.db"
    init_db(db_path)
    menu_date = "2026-08-12"

    client = FakeSkylightClient()
    client.categories.append(FakeObj(id="cat-breakfast", label="Breakfast"))
    prior_sitting = client.seed(
        "Existing Special",
        category_id="cat-breakfast",
        notes=SCHOOL_BREAKFAST_MARKER,
        menu_date=menu_date,
    )

    # Simulate network / fetch error when falling back to SchoolCafe
    monkeypatch.setattr(
        breakfast_publisher,
        "read_week_breakfast",
        lambda _d, _path: WeekMenuRead(days=None, source_config=None, error="HTTP 503 Service Unavailable"),
    )

    publisher = BreakfastPublisher(db_path, lambda: PyskylightAdapter(client, "frame-1"))
    outcomes = publisher.publish([date.fromisoformat(menu_date)])

    assert len(outcomes) == 1
    assert outcomes[0].status == "failed"
    assert "HTTP 503" in (outcomes[0].message or "")
    # Must NOT delete existing sitting on fetch error
    assert str(prior_sitting.id) not in client.deleted_ids
    assert any(s.id == prior_sitting.id for s in client.sittings)


def test_breakfast_publisher_uses_day_entrees_for_fallback(monkeypatch, tmp_path: Path):
    from lunch_planner.publication import breakfast_publisher
    from lunch_planner.school_menu.models import DayMenu, MenuItem
    from lunch_planner.school_menu.week_menu import WeekMenuRead

    db_path = tmp_path / "app.db"
    init_db(db_path)
    menu_date = "2026-08-12"

    client = FakeSkylightClient()
    client.categories.append(FakeObj(id="cat-breakfast", label="Breakfast"))

    week_days = [
        DayMenu(
            date(2026, 8, 12),
            [
                MenuItem("Orange Juice", "BREAKFAST JUICE"),
                MenuItem("Breakfast Taco", "BREAKFAST ENTREE"),
            ],
        )
    ]
    monkeypatch.setattr(
        breakfast_publisher,
        "read_week_breakfast",
        lambda _d, _path: WeekMenuRead(days=week_days, source_config=None),
    )

    publisher = BreakfastPublisher(db_path, lambda: PyskylightAdapter(client, "frame-1"))
    outcomes = publisher.publish([date.fromisoformat(menu_date)])

    assert len(outcomes) == 1
    assert outcomes[0].status == "published"
    assert outcomes[0].special == "Breakfast Taco"

