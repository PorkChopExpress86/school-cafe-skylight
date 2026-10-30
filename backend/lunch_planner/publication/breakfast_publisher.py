"""Domain workflow for publishing school breakfast specials to Skylight."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from lunch_planner.menu_catalog import persistence as catalog_db
from lunch_planner.menu_catalog.display_read import MenuItemDisplayRead
from lunch_planner.publication.models import SCHOOL_BREAKFAST_MARKER
from lunch_planner.school_menu.breakfast import resolve_featured_breakfast_special
from lunch_planner.school_menu.week_menu import read_week_breakfast

if TYPE_CHECKING:
    from lunch_planner.publication.publisher import SkylightAdapter

logger = logging.getLogger(__name__)

BreakfastPublicationStatus = Literal["published", "updated", "removed", "skipped", "failed"]


@dataclass(frozen=True)
class BreakfastDateOutcome:
    """The outcome of publishing school breakfast for one date."""

    menu_date: str
    status: BreakfastPublicationStatus
    special: str | None = None
    sitting_id: str | None = None
    message: str | None = None


class BreakfastPublisher:
    """Publish school breakfast specials directly to the Skylight Breakfast meal category."""

    def __init__(
        self,
        db_path: Path,
        adapter_factory: Callable[[], SkylightAdapter] | None = None,
    ) -> None:
        self._db_path = db_path
        self._adapter_factory = adapter_factory

    def publish(
        self,
        dates: Sequence[date],
        adapter: SkylightAdapter | None = None,
    ) -> list[BreakfastDateOutcome]:
        """Publish or update school breakfast specials for requested dates."""
        if not dates:
            return []

        should_close = False
        if adapter is None:
            if self._adapter_factory is None:
                return [
                    BreakfastDateOutcome(
                        menu_date=d.isoformat(),
                        status="skipped",
                        message="Skylight adapter not configured.",
                    )
                    for d in dates
                ]
            adapter = self._adapter_factory()
            should_close = True

        try:
            return self._publish_dates(dates, adapter)
        finally:
            if should_close:
                adapter.close()

    def _publish_dates(
        self,
        dates: Sequence[date],
        adapter: SkylightAdapter,
    ) -> list[BreakfastDateOutcome]:
        """Publish breakfast specials for a sequence of dates to Skylight.

        Args:
            dates: The school dates to publish.
            adapter: Active Skylight client adapter session.

        Returns:
            List of date-by-date publication outcomes.
        """
        try:
            breakfast_id = adapter.resolve_breakfast_category_id()
        except Exception as exc:  # noqa: BLE001
            return [
                BreakfastDateOutcome(
                    menu_date=d.isoformat(),
                    status="failed",
                    message=f"Could not resolve breakfast meal category: {exc}",
                )
                for d in dates
            ]

        if breakfast_id is None:
            return [
                BreakfastDateOutcome(
                    menu_date=d.isoformat(),
                    status="failed",
                    message="Could not find a 'Breakfast' meal category on this Skylight frame.",
                )
                for d in dates
            ]

        try:
            all_recipes = adapter.list_recipes()
            recipes = {recipe.summary.strip(): recipe for recipe in all_recipes}
            recipes_by_id = {recipe.id: recipe for recipe in all_recipes}
        except Exception as exc:  # noqa: BLE001
            return [
                BreakfastDateOutcome(
                    menu_date=d.isoformat(),
                    status="failed",
                    message=f"Could not list recipes: {exc}",
                )
                for d in dates
            ]

        date_strs = [d.isoformat() for d in dates]
        try:
            db_breakfast = catalog_db.fetch_breakfast_items_for_dates(date_strs, self._db_path)
        except Exception:  # noqa: BLE001
            db_breakfast = {}
        display = MenuItemDisplayRead.read(self._db_path)

        outcomes: list[BreakfastDateOutcome] = []
        for d, menu_date in zip(dates, date_strs):
            outcome = self._publish_single_date(
                d,
                menu_date,
                adapter,
                breakfast_id,
                db_breakfast.get(menu_date),
                display,
                recipes,
                recipes_by_id,
            )
            outcomes.append(outcome)

        return outcomes

    def _publish_single_date(
        self,
        target_date: date,
        menu_date: str,
        adapter: SkylightAdapter,
        breakfast_id: str,
        raw_items: list[str] | None,
        display: MenuItemDisplayRead,
        recipes: dict[str, Any],
        recipes_by_id: dict[str, Any],
    ) -> BreakfastDateOutcome:
        """Publish or reconcile the breakfast special for a single date.

        Args:
            target_date: Calendar date object for the day being published.
            menu_date: ISO 8601 string representation of the date (YYYY-MM-DD).
            adapter: Active Skylight client adapter session.
            breakfast_id: Skylight category ID for Breakfast.
            raw_items: Stored raw menu item descriptions from catalog DB, if available.
            display: MenuItemDisplayRead resolver for casing and overrides.
            recipes: Mapping of recipe summary titles to SkylightRecipe objects.
            recipes_by_id: Mapping of recipe IDs to SkylightRecipe objects.

        Returns:
            The publication outcome for the given date.
        """
        items = raw_items
        fetch_error: str | None = None
        if not items and target_date.weekday() < 5:
            try:
                week_menu = read_week_breakfast(target_date, self._db_path)
                if week_menu.error:
                    fetch_error = week_menu.error
                elif week_menu.days is not None:
                    for day in week_menu.days:
                        if day.date.isoformat() == menu_date:
                            items = [item.description for item in day.entrees]
                            break
            except Exception as exc:  # noqa: BLE001
                fetch_error = f"{type(exc).__name__}: {exc}"

        if fetch_error is not None:
            return BreakfastDateOutcome(
                menu_date=menu_date,
                status="failed",
                message=f"Could not retrieve breakfast items: {fetch_error}",
            )

        special = resolve_featured_breakfast_special(items, display=display)

        try:
            sittings = adapter.list_breakfast_sittings(menu_date, breakfast_id)
        except Exception as exc:  # noqa: BLE001
            return BreakfastDateOutcome(
                menu_date=menu_date,
                status="failed",
                special=special,
                message=f"Could not list existing breakfast sittings: {exc}",
            )

        owned_sittings = [s for s in sittings if SCHOOL_BREAKFAST_MARKER in s.notes]

        if special is None:
            # Non-school day or no breakfast served: remove any prior owned sitting
            deleted_count = 0
            for sitting in owned_sittings:
                try:
                    adapter.delete_sitting(sitting.id, menu_date)
                    deleted_count += 1
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Failed to delete owned breakfast sitting %s: %s", sitting.id, exc)
            status: BreakfastPublicationStatus = "removed" if deleted_count > 0 else "skipped"
            return BreakfastDateOutcome(menu_date=menu_date, status=status)

        recipe = recipes.get(special)
        if recipe is None:
            try:
                recipe = adapter.create_recipe(
                    summary=special,
                    description=f"{special} (from school breakfast menu)",
                    category_id=breakfast_id,
                )
                recipes[special] = recipe
                recipes_by_id[recipe.id] = recipe
            except Exception as exc:  # noqa: BLE001
                return BreakfastDateOutcome(
                    menu_date=menu_date,
                    status="failed",
                    special=special,
                    message=f"Could not create recipe for {special}: {exc}",
                )

        if not owned_sittings:
            try:
                sitting = adapter.create_sitting(
                    menu_date=menu_date,
                    category_id=breakfast_id,
                    recipe_id=recipe.id,
                    notes=SCHOOL_BREAKFAST_MARKER,
                )
                return BreakfastDateOutcome(
                    menu_date=menu_date,
                    status="published",
                    special=special,
                    sitting_id=sitting.id,
                )
            except Exception as exc:  # noqa: BLE001
                return BreakfastDateOutcome(
                    menu_date=menu_date,
                    status="failed",
                    special=special,
                    message=f"Could not create sitting: {exc}",
                )

        primary = owned_sittings[0]
        if primary.meal_recipe_id != recipe.id or primary.notes != SCHOOL_BREAKFAST_MARKER:
            try:
                sitting = adapter.update_sitting(
                    sitting_id=primary.id,
                    menu_date=menu_date,
                    recipe_id=recipe.id,
                    notes=SCHOOL_BREAKFAST_MARKER,
                )
                sitting_id = sitting.id
            except Exception as exc:  # noqa: BLE001
                return BreakfastDateOutcome(
                    menu_date=menu_date,
                    status="failed",
                    special=special,
                    message=f"Could not update sitting {primary.id}: {exc}",
                )
        else:
            sitting_id = primary.id

        # Delete any duplicate owned sittings from previous runs
        for dup in owned_sittings[1:]:
            try:
                adapter.delete_sitting(dup.id, menu_date)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to delete duplicate owned breakfast sitting %s: %s", dup.id, exc)

        return BreakfastDateOutcome(
            menu_date=menu_date,
            status="updated",
            special=special,
            sitting_id=sitting_id,
        )
