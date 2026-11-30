"""Tests for translating pyskylight models at the publication boundary."""

from __future__ import annotations

from conftest import MENU_DATE, FakeSkylightClient

from lunch_planner.publication.models import SkylightRecipe, SkylightSitting
from lunch_planner.publication.skylight_adapter import PyskylightAdapter


def test_adapter_returns_only_publication_owned_recipe_and_sitting_fields():
    client = FakeSkylightClient()
    adapter = PyskylightAdapter(client, "frame-1")
    recipe = adapter.create_recipe("P- Cheese Pizza", "", "cat-lunch")
    sitting = adapter.create_sitting(MENU_DATE, "cat-lunch", recipe.id)

    assert recipe == SkylightRecipe(id=client.recipes[0].id, summary="P- Cheese Pizza")
    assert sitting == SkylightSitting(id=client.sittings[0].id, meal_recipe_id=client.recipes[0].id)
    assert adapter.list_recipes() == [recipe]
    assert adapter.list_lunch_sittings(MENU_DATE, "cat-lunch") == [
        sitting
    ]


def test_adapter_resolves_breakfast_category_and_captures_notes():
    client = FakeSkylightClient()
    adapter = PyskylightAdapter(client, "frame-1")
    assert adapter.resolve_breakfast_category_id() is None

    from conftest import FakeObj
    client.categories.append(FakeObj(id="cat-breakfast", label="Breakfast"))
    assert adapter.resolve_breakfast_category_id() == "cat-breakfast"

    recipe = adapter.create_recipe("French Toast Sticks", "", "cat-breakfast")
    sitting = adapter.create_sitting(
        MENU_DATE, "cat-breakfast", recipe.id, notes="[School Breakfast]"
    )
    assert sitting == SkylightSitting(
        id=client.sittings[0].id,
        meal_recipe_id=recipe.id,
        notes="[School Breakfast]",
    )
    assert adapter.list_breakfast_sittings(MENU_DATE, "cat-breakfast") == [sitting]

    new_recipe = adapter.create_recipe("Pancakes", "", "cat-breakfast")
    updated = adapter.update_sitting(
        sitting.id, MENU_DATE, recipe_id=new_recipe.id, notes="[School Breakfast]"
    )
    assert updated.meal_recipe_id == new_recipe.id
    assert updated.notes == "[School Breakfast]"
