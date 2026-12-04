"""Domain workflow for publishing school breakfast specials to Skylight."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Protocol

from lunch_planner.publication.models import SCHOOL_BREAKFAST_MARKER
from lunch_planner.publication.skylight_adapter import (
    PyskylightAdapter,
    skylight_configured,
    skylight_frame_id,
    skylight_login,
)
from lunch_planner.school_menu.breakfast import BreakfastSpecialResult, NoBreakfast, Unknown, read_breakfast_specials

if TYPE_CHECKING:
    from lunch_planner.publication.publisher import SkylightAdapter

logger = logging.getLogger(__name__)

BreakfastPublicationStatus = Literal["published", "updated", "removed", "skipped", "failed"]
SKYLIGHT_NOT_CONFIGURED = "Skylight not configured"


@dataclass(frozen=True)
class BreakfastDateOutcome:
    """The outcome of publishing school breakfast for one date."""

    menu_date: str
    status: BreakfastPublicationStatus
    special: str | None = None
    sitting_id: str | None = None
    message: str | None = None


def skipped_not_configured(dates: Sequence[date]) -> list[BreakfastDateOutcome]:
    """Every date skipped because Skylight is not configured."""
    return [BreakfastDateOutcome(d.isoformat(), "skipped", message=SKYLIGHT_NOT_CONFIGURED) for d in dates]


@dataclass(frozen=True)
class BreakfastPublicationSummary:
    """Per-status date counts, the first failed date's error, and the first skip reason."""

    published: int = 0
    updated: int = 0
    removed: int = 0
    skipped: int = 0
    failed: int = 0
    first_error: str | None = None
    skip_reason: str | None = None

    @classmethod
    def of(cls, outcomes: Sequence[BreakfastDateOutcome]) -> BreakfastPublicationSummary:
        """Count outcomes by status, keeping the first failed and the first skipped date's message."""
        statuses = [outcome.status for outcome in outcomes]
        return cls(
            published=statuses.count("published"),
            updated=statuses.count("updated"),
            removed=statuses.count("removed"),
            skipped=statuses.count("skipped"),
            failed=statuses.count("failed"),
            first_error=next((o.message for o in outcomes if o.status == "failed" and o.message), None),
            skip_reason=next((o.message for o in outcomes if o.status == "skipped" and o.message), None),
        )

    @property
    def ok(self) -> bool:
        """True unless some date failed; skipped dates (e.g. Skylight not configured) are not failures."""
        return self.failed == 0

    @property
    def message(self) -> str:
        """Human-readable summary, e.g. ``Breakfast: 15 updated, 2 failed (first error)``.

        Without a failure, the skip reason is shown instead, e.g. ``Breakfast: 20 skipped (Skylight not configured)``.
        """
        counts = [
            f"{count} {status}"
            for status, count in (
                ("published", self.published),
                ("updated", self.updated),
                ("removed", self.removed),
                ("skipped", self.skipped),
                ("failed", self.failed),
            )
            if count
        ]
        message = f"Breakfast: {', '.join(counts) or 'no dates'}"
        detail = self.first_error or self.skip_reason
        return f"{message} ({detail})" if detail else message


class BreakfastPublication(Protocol):
    """The link through which a Menu Catalog Refresh or Meal-plan Publication publishes school breakfast.

    Meal-plan Publication passes its open Skylight session as ``adapter``; without one, a session is opened.
    """

    def publish(
        self,
        dates: Sequence[date],
        adapter: SkylightAdapter | None = None,
    ) -> Sequence[BreakfastDateOutcome]: ...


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
                return skipped_not_configured(dates)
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
            recipes = {recipe.summary.strip(): recipe for recipe in adapter.list_recipes()}
        except Exception as exc:  # noqa: BLE001
            return [
                BreakfastDateOutcome(
                    menu_date=d.isoformat(),
                    status="failed",
                    message=f"Could not list recipes: {exc}",
                )
                for d in dates
            ]

        specials = read_breakfast_specials(dates, self._db_path, live_fallback=True)

        return [self._publish_single_date(d, adapter, breakfast_id, specials[d], recipes) for d in dates]

    def _publish_single_date(
        self,
        target_date: date,
        adapter: SkylightAdapter,
        breakfast_id: str,
        result: BreakfastSpecialResult,
        recipes: dict[str, Any],
    ) -> BreakfastDateOutcome:
        menu_date = target_date.isoformat()
        if isinstance(result, Unknown):
            return BreakfastDateOutcome(
                menu_date=menu_date,
                status="failed",
                message=f"Could not retrieve breakfast items: {result.error}",
            )

        special = None if isinstance(result, NoBreakfast) else result.text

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

        current = next(
            (s for s in owned_sittings if s.meal_recipe_id == recipe.id and s.notes == SCHOOL_BREAKFAST_MARKER),
            None,
        )
        if current is None:
            # Replace by creating first, so a failure never leaves the date without breakfast
            try:
                current = adapter.create_sitting(
                    menu_date=menu_date,
                    category_id=breakfast_id,
                    recipe_id=recipe.id,
                    notes=SCHOOL_BREAKFAST_MARKER,
                )
            except Exception as exc:  # noqa: BLE001
                return BreakfastDateOutcome(
                    menu_date=menu_date,
                    status="failed",
                    special=special,
                    message=f"Could not replace sitting {owned_sittings[0].id}: {exc}",
                )

        # Delete replaced and duplicate owned sittings; a leftover is removed on the next run
        for stale in owned_sittings:
            if stale.id == current.id:
                continue
            try:
                adapter.delete_sitting(stale.id, menu_date)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to delete stale owned breakfast sitting %s: %s", stale.id, exc)

        return BreakfastDateOutcome(
            menu_date=menu_date,
            status="updated",
            special=special,
            sitting_id=current.id,
        )


def default_breakfast_publication(db_path: Path) -> BreakfastPublisher:
    """Create the production Breakfast Publication; without Skylight credentials it skips every date."""
    if not skylight_configured():
        return BreakfastPublisher(db_path)
    return BreakfastPublisher(db_path, lambda: PyskylightAdapter(skylight_login(), skylight_frame_id()))
