"""In-memory Skylight adapter and Skylight Connection shared across the offline suite.

The adapter stands in for the production adapter at the publication seam, so publication
tests assert Skylight state without going through pyskylight translation. Tests
of the production adapter itself use the fake pyskylight client in test_skylight_adapter.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from lunch_planner.publication.models import SkylightRecipe, SkylightSitting
from lunch_planner.publication.skylight_adapter import (
    SKYLIGHT_NOT_CONFIGURED_MESSAGE,
    SkylightAdapter,
    SkylightCredentials,
)
from lunch_planner.school_menu.models import Meal


@dataclass(frozen=True)
class StoredSitting:
    """A sitting as it sits on the in-memory Skylight calendar."""

    id: str
    menu_date: str
    category_id: str
    recipe_id: str
    notes: str = ""


TEST_CREDENTIALS = SkylightCredentials(email="test@example.com", password="secret", frame_id="frame-1", base_url="")


class InMemorySkylightConnection:
    """Skylight Connection for tests: opens ``adapter`` (a fresh in-memory adapter by default).

    It publishes ``credentials`` through their own narrowed view, so a route that leaked the
    password would show it, and is configured when they are complete. A test may replace
    ``credentials`` to blank a setting.
    """

    def __init__(
        self,
        adapter: SkylightAdapter | None = None,
        *,
        credentials: SkylightCredentials = TEST_CREDENTIALS,
    ) -> None:
        self.adapter = adapter if adapter is not None else InMemorySkylightAdapter()
        self.credentials = credentials
        self.opened = 0

    @property
    def configured(self) -> bool:
        return self.credentials.complete

    def published(self) -> dict[str, str]:
        return self.credentials.published()

    def open(self) -> SkylightAdapter:
        if not self.configured:
            raise RuntimeError(SKYLIGHT_NOT_CONFIGURED_MESSAGE)
        self.opened += 1
        return self.adapter


class InMemorySkylightAdapter:
    """Skylight calendar held in memory, with meal categories keyed by Meal label.

    ``fail(operation, key)`` makes the named adapter operation raise. Without a key every
    call fails; with one, only calls about that key: the sitting ID for ``delete_sitting``,
    the Meal value for ``resolve_category_id``, the date for ``list_sittings``, and the recipe summary for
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

    def recover(self, operation: str, key: str | None = None) -> None:
        """Undo an earlier ``fail(operation, key)``."""
        self._failures.discard((operation, key))

    def seed(self, summary: str, menu_date: str, meal: Meal = Meal.LUNCH, notes: str = "") -> StoredSitting:
        """A recipe and sitting already on the calendar before publication runs."""
        category_id = self._category_id(meal)
        assert category_id is not None
        recipe = SkylightRecipe(id=self._new_id("recipe"), summary=summary)
        self.recipes.append(recipe)
        sitting = StoredSitting(self._new_id("sitting"), menu_date, category_id, recipe.id, notes)
        self.sittings.append(sitting)
        return sitting

    def summary_of(self, sitting: StoredSitting) -> str:
        return next((recipe.summary for recipe in self.recipes if recipe.id == sitting.recipe_id), "<no recipe>")

    def summaries(self) -> list[str]:
        """Recipe titles of every sitting on the calendar, sorted."""
        return sorted(self.summary_of(sitting) for sitting in self.sittings)

    # --- adapter interface ------------------------------------------------

    def resolve_category_id(self, meal: Meal) -> str | None:
        self._check("resolve_category_id", meal.value)
        return self._category_id(meal)

    def list_recipes(self) -> list[SkylightRecipe]:
        self._check("list_recipes")
        return list(self.recipes)

    def list_sittings(self, menu_date: str, category_id: str) -> list[SkylightSitting]:
        if self.on_list_sittings is not None:
            self.on_list_sittings(menu_date)
        self._check("list_sittings", menu_date)
        return [
            _translated(s) for s in self.sittings if s.menu_date == menu_date and s.category_id == category_id
        ]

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

    def close(self) -> None:
        self.closed = True

    # --- internals --------------------------------------------------------

    def _check(self, operation: str, key: str | None = None) -> None:
        if (operation, None) in self._failures or (key is not None and (operation, key) in self._failures):
            raise RuntimeError(f"simulated {operation} failure")

    def _category_id(self, meal: Meal) -> str | None:
        return next((cid for label, cid in self.categories.items() if label.lower() == meal.value), None)

    def _new_id(self, kind: str) -> str:
        self._next_id += 1
        return f"{kind}-{self._next_id}"


def _translated(sitting: StoredSitting) -> SkylightSitting:
    return SkylightSitting(id=sitting.id, meal_recipe_id=sitting.recipe_id, notes=sitting.notes)
