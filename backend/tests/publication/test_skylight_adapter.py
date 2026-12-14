"""Tests for translating pyskylight models at the publication boundary."""

from __future__ import annotations

import pytest
from conftest import MENU_DATE

from lunch_planner.publication.models import SkylightRecipe, SkylightSitting
from lunch_planner.publication.skylight_adapter import PyskylightAdapter
from lunch_planner.school_menu.models import Meal


class FakeObj:
    """Stand-in for a pyskylight model object."""

    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)

    def __repr__(self) -> str:
        return f"FakeObj({self.__dict__})"


class FakeSkylightClient:
    """In-memory replacement for pyskylight's SkylightClient, for the production adapter's translation tests."""

    def __init__(self):
        self.categories = [
            FakeObj(id="cat-lunch", label="Lunch"),
            FakeObj(id="cat-dinner", label="Dinner"),
        ]
        self.recipes: list[FakeObj] = []
        self.sittings: list[FakeObj] = []
        self.deleted_ids: list[str] = []
        self.fail_create_recipe_for: set[str] = set()
        self.fail_create_sitting_for: set[str] = set()
        self.closed = False
        self._next_id = 100

    def _new_id(self) -> str:
        self._next_id += 1
        return str(self._next_id)

    # --- pyskylight surface used by the app -------------------------------

    def list_meal_categories(self, frame_id):
        return self.categories

    def list_recipes(self, frame_id):
        return self.recipes

    def list_sittings(self, frame_id, date_min, date_max):
        return self.sittings

    def create_recipe(self, frame_id, summary, description, meal_category_id):
        if summary in self.fail_create_recipe_for:
            raise RuntimeError(f"simulated create_recipe failure for {summary!r}")
        recipe = FakeObj(id=self._new_id(), summary=summary)
        self.recipes.append(recipe)
        return recipe

    def create_sitting(self, frame_id, date, meal_category_id, meal_recipe_id, extra=None):
        recipe = self.recipe_by_id(meal_recipe_id)
        if recipe is not None and recipe.summary in self.fail_create_sitting_for:
            raise RuntimeError(f"simulated create_sitting failure for {recipe.summary!r}")
        notes = (extra or {}).get("notes", "") if extra else ""
        sitting = FakeObj(
            id=self._new_id(),
            meal_category_id=meal_category_id,
            meal_recipe_id=meal_recipe_id,
            dates=[date],
            notes=notes,
        )
        self.sittings.append(sitting)
        return sitting

    def delete_sitting(self, frame_id, sitting_id, date):
        self.deleted_ids.append(str(sitting_id))
        self.sittings = [s for s in self.sittings if str(s.id) != str(sitting_id)]

    def close(self):
        self.closed = True

    def recipe_by_id(self, recipe_id):
        return next((r for r in self.recipes if str(r.id) == str(recipe_id)), None)


def test_adapter_returns_only_publication_owned_recipe_and_sitting_fields():
    client = FakeSkylightClient()
    adapter = PyskylightAdapter(client, "frame-1")
    recipe = adapter.create_recipe("P- Cheese Pizza", "", "cat-lunch")
    sitting = adapter.create_sitting(MENU_DATE, "cat-lunch", recipe.id)

    assert recipe == SkylightRecipe(id=client.recipes[0].id, summary="P- Cheese Pizza")
    assert sitting == SkylightSitting(id=client.sittings[0].id, meal_recipe_id=client.recipes[0].id)
    assert adapter.list_recipes() == [recipe]
    assert adapter.list_sittings(MENU_DATE, "cat-lunch") == [sitting]


@pytest.mark.parametrize(
    ("meal", "label"),
    [(Meal.LUNCH, "LUNCH"), (Meal.LUNCH, "lunch"), (Meal.BREAKFAST, "Breakfast"), (Meal.BREAKFAST, "BREAKFAST")],
)
def test_category_lookup_matches_the_meal_label_ignoring_case(meal, label):
    client = FakeSkylightClient()
    client.categories = [FakeObj(id="cat-dinner", label="Dinner"), FakeObj(id="cat-match", label=label)]

    assert PyskylightAdapter(client, "frame-1").resolve_category_id(meal) == "cat-match"


@pytest.mark.parametrize("meal", list(Meal))
def test_category_lookup_returns_none_without_a_matching_label(meal):
    client = FakeSkylightClient()
    client.categories = [FakeObj(id="cat-dinner", label="Dinner"), FakeObj(id="cat-none", label=None)]

    assert PyskylightAdapter(client, "frame-1").resolve_category_id(meal) is None


def test_sitting_listing_filters_by_category_and_date():
    client = FakeSkylightClient()
    adapter = PyskylightAdapter(client, "frame-1")
    recipe = adapter.create_recipe("French Toast Sticks", "", "cat-breakfast")
    wanted = adapter.create_sitting(MENU_DATE, "cat-breakfast", recipe.id)
    adapter.create_sitting(MENU_DATE, "cat-lunch", recipe.id)
    adapter.create_sitting("2026-08-13", "cat-breakfast", recipe.id)

    assert adapter.list_sittings(MENU_DATE, "cat-breakfast") == [wanted]


def test_sitting_listing_wraps_client_errors_with_the_date():
    client = FakeSkylightClient()

    def fail(frame_id, date_min, date_max):
        raise ConnectionError("offline")

    client.list_sittings = fail

    with pytest.raises(RuntimeError, match=f"list_sittings\\({MENU_DATE}\\): offline"):
        PyskylightAdapter(client, "frame-1").list_sittings(MENU_DATE, "cat-lunch")


def test_sitting_creation_writes_the_note():
    client = FakeSkylightClient()
    adapter = PyskylightAdapter(client, "frame-1")
    recipe = adapter.create_recipe("French Toast Sticks", "", "cat-breakfast")

    sitting = adapter.create_sitting(MENU_DATE, "cat-breakfast", recipe.id, notes="[School Breakfast]")

    assert client.sittings[0].notes == "[School Breakfast]"
    assert sitting == SkylightSitting(id=client.sittings[0].id, meal_recipe_id=recipe.id, notes="[School Breakfast]")
    assert adapter.list_sittings(MENU_DATE, "cat-breakfast") == [sitting]


def test_a_sitting_without_a_recipe_translates_with_an_empty_recipe_id():
    client = FakeSkylightClient()
    client.sittings.append(
        FakeObj(id="free-form-1", meal_category_id="cat-lunch", meal_recipe_id=None, dates=[MENU_DATE], notes="")
    )

    [sitting] = PyskylightAdapter(client, "frame-1").list_sittings(MENU_DATE, "cat-lunch")

    assert sitting == SkylightSitting(id="free-form-1", meal_recipe_id="")
