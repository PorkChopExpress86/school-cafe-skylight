"""In-memory Skylight adapter shared by the Meal-plan and Breakfast Publication tests.

It stands in for the production adapter at the publication seam, so publication
tests assert Skylight state without going through pyskylight translation. Tests
of the production adapter itself use the fake pyskylight client in conftest.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from lunch_planner.publication.models import SkylightRecipe, SkylightSitting


@dataclass(frozen=True)
class StoredSitting:
    """A sitting as it sits on the in-memory Skylight calendar."""

    id: str
    menu_date: str
    category_id: str
    recipe_id: str
    notes: str = ""


class InMemorySkylightAdapter:
    """Skylight calendar held in memory, with meal categories keyed by Meal label.

    ``fail(operation, key)`` makes the named adapter operation raise. Without a key every
    call fails; with one, only calls about that key: the sitting ID for ``delete_sitting``
    and ``update_sitting``, the date for sitting listings, and the recipe summary for
    ``create_recipe`` and ``create_sitting``.
    """

    def __init__(self) -> None:
        self.categories: dict[str, str] = {"Lunch": "cat-lunch", "Breakfast": "cat-breakfast"}
        self.recipes: list[SkylightRecipe] = []
        self.sittings: list[StoredSitting] = []
        self.on_list_sittings: Callable[[str], None] | None = None
        self.closed = False
        self._failures: set[tuple[str, str | None]] = set()
        self._next_id = 0

    # --- test controls ----------------------------------------------------

    def fail(self, operation: str, key: str | None = None) -> None:
        self._failures.add((operation, key))

    def seed(self, summary: str, menu_date: str, meal: str = "Lunch", notes: str = "") -> StoredSitting:
        """A recipe and sitting already on the calendar before publication runs."""
        category_id = self.categories[meal]
        recipe = SkylightRecipe(id=self._new_id("recipe"), summary=summary)
        self.recipes.append(recipe)
        sitting = StoredSitting(self._new_id("sitting"), menu_date, category_id, recipe.id, notes)
        self.sittings.append(sitting)
        return sitting

    def summary_of(self, sitting: StoredSitting) -> str:
        return next(recipe.summary for recipe in self.recipes if recipe.id == sitting.recipe_id)

    def summaries(self) -> list[str]:
        """Recipe titles of every sitting on the calendar, sorted."""
        return sorted(self.summary_of(sitting) for sitting in self.sittings)

    # --- adapter interface ------------------------------------------------

    def resolve_lunch_category_id(self) -> str | None:
        self._check("resolve_lunch_category_id")
        return self._category_id("Lunch")

    def resolve_breakfast_category_id(self) -> str | None:
        self._check("resolve_breakfast_category_id")
        return self._category_id("Breakfast")

    def list_recipes(self) -> list[SkylightRecipe]:
        self._check("list_recipes")
        return list(self.recipes)

    def list_lunch_sittings(self, menu_date: str, lunch_id: str) -> list[SkylightSitting]:
        return self._list_sittings("list_lunch_sittings", menu_date, lunch_id)

    def list_breakfast_sittings(self, menu_date: str, breakfast_id: str) -> list[SkylightSitting]:
        return self._list_sittings("list_breakfast_sittings", menu_date, breakfast_id)

    def delete_sitting(self, sitting_id: str, menu_date: str) -> None:
        self._check("delete_sitting", sitting_id)
        self.sittings = [s for s in self.sittings if not (s.id == sitting_id and s.menu_date == menu_date)]

    def create_recipe(self, summary: str, description: str, category_id: str) -> SkylightRecipe:
        self._check("create_recipe", summary)
        recipe = SkylightRecipe(id=self._new_id("recipe"), summary=summary)
        self.recipes.append(recipe)
        return recipe

    def create_sitting(self, menu_date: str, category_id: str, recipe_id: str, notes: str = "") -> SkylightSitting:
        sitting = StoredSitting(self._new_id("sitting"), menu_date, category_id, recipe_id, notes)
        self._check("create_sitting", self.summary_of(sitting))
        self.sittings.append(sitting)
        return _translated(sitting)

    def update_sitting(self, sitting_id: str, menu_date: str, recipe_id: str, notes: str = "") -> SkylightSitting:
        self._check("update_sitting", sitting_id)
        [current] = [s for s in self.sittings if s.id == sitting_id and s.menu_date == menu_date]
        updated = replace(current, recipe_id=recipe_id, notes=notes)
        self.sittings = [updated if s is current else s for s in self.sittings]
        return _translated(updated)

    def close(self) -> None:
        self.closed = True

    # --- internals --------------------------------------------------------

    def _check(self, operation: str, key: str | None = None) -> None:
        if (operation, None) in self._failures or (key is not None and (operation, key) in self._failures):
            raise RuntimeError(f"simulated {operation} failure")

    def _category_id(self, meal: str) -> str | None:
        return next((cid for label, cid in self.categories.items() if label.lower() == meal.lower()), None)

    def _list_sittings(self, operation: str, menu_date: str, category_id: str) -> list[SkylightSitting]:
        if self.on_list_sittings is not None:
            self.on_list_sittings(menu_date)
        self._check(operation, menu_date)
        return [
            _translated(s) for s in self.sittings if s.menu_date == menu_date and s.category_id == category_id
        ]

    def _new_id(self, kind: str) -> str:
        self._next_id += 1
        return f"{kind}-{self._next_id}"


def _translated(sitting: StoredSitting) -> SkylightSitting:
    return SkylightSitting(id=sitting.id, meal_recipe_id=sitting.recipe_id, notes=sitting.notes)
