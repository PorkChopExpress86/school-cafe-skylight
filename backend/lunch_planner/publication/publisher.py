"""Deep module for publishing local Selections to a Skylight meal plan."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date
from pathlib import Path
from threading import Lock
from typing import Protocol

from lunch_planner.planner.models import MAKE_AT_HOME
from lunch_planner.publication import persistence as publication_persistence
from lunch_planner.publication.breakfast_publisher import BreakfastDateOutcome, BreakfastPublication
from lunch_planner.publication.models import (
    DatePublicationOutcome,
    DatePublicationStatus,
    FrozenSelection,
    KidPublicationOutcome,
    PublicationResult,
    SkylightRecipe,
    SkylightSitting,
)

_publication_lock = Lock()
_active_publications: set[tuple[str, str]] = set()


class SkylightAdapter(Protocol):
    """External seam used by Meal-plan Publication."""

    def resolve_lunch_category_id(self) -> str | None: ...

    def resolve_breakfast_category_id(self) -> str | None: ...

    def list_recipes(self) -> list[SkylightRecipe]: ...

    def list_lunch_sittings(self, menu_date: str, lunch_id: str) -> list[SkylightSitting]: ...

    def list_breakfast_sittings(self, menu_date: str, breakfast_id: str) -> list[SkylightSitting]: ...

    def delete_sitting(self, sitting_id: str, menu_date: str) -> None: ...

    def create_recipe(self, summary: str, description: str, category_id: str) -> SkylightRecipe: ...

    def create_sitting(
        self,
        menu_date: str,
        category_id: str,
        recipe_id: str,
        notes: str = "",
    ) -> SkylightSitting: ...

    def update_sitting(
        self,
        sitting_id: str,
        menu_date: str,
        recipe_id: str,
        notes: str = "",
    ) -> SkylightSitting: ...

    def close(self) -> None: ...


class MealPlanPublisher:
    """Publish one frozen Selection snapshot through one Skylight adapter session."""

    def __init__(
        self,
        db_path: Path,
        adapter_factory: Callable[[], SkylightAdapter],
        breakfast_publication: BreakfastPublication,
    ) -> None:
        self._db_path = db_path
        self._adapter_factory = adapter_factory
        self._breakfast_publication = breakfast_publication

    def publish(self, dates: Sequence[date]) -> PublicationResult:
        requested_dates = list(dict.fromkeys(dates))
        claimed_dates, busy_dates = self._claim_dates(requested_dates)
        outcomes_by_date = {
            value.isoformat(): DatePublicationOutcome(
                menu_date=value.isoformat(),
                status="busy",
                kid_outcomes=[],
                phase="concurrency",
                message="Meal-plan Publication is already in progress for this date.",
            )
            for value in busy_dates
        }
        if not claimed_dates:
            return PublicationResult([outcomes_by_date[value.isoformat()] for value in requested_dates], [])

        try:
            snapshots = publication_persistence.read_frozen_selections(self._db_path, claimed_dates)
            try:
                adapter = self._adapter_factory()
            except Exception as exc:  # noqa: BLE001
                message = f"Could not connect to Skylight: {exc}"
                outcomes_by_date.update(
                    {
                        menu_date: DatePublicationOutcome(
                            menu_date=menu_date,
                            status="blocked",
                            kid_outcomes=[],
                            phase="connection",
                            message=message,
                        )
                        for menu_date in snapshots
                    }
                )
                return PublicationResult(
                    [outcomes_by_date[value.isoformat()] for value in requested_dates],
                    _failed_breakfast(claimed_dates, message),
                )
            try:
                try:
                    lunch_id = adapter.resolve_lunch_category_id()
                    lunch_error = None
                except Exception as exc:  # noqa: BLE001
                    lunch_id = None
                    lunch_error = f"Could not discover Skylight meal categories: {exc}"
                if lunch_id is None:
                    outcomes_by_date.update(
                        {
                            menu_date: DatePublicationOutcome(
                                menu_date=menu_date,
                                status="blocked",
                                kid_outcomes=[],
                                phase="discovery",
                                message=(
                                    lunch_error or "Could not find a 'Lunch' meal category on this Skylight frame."
                                ),
                            )
                            for menu_date in snapshots
                        }
                    )
                else:
                    try:
                        all_recipes = adapter.list_recipes()
                    except Exception as exc:  # noqa: BLE001
                        outcomes_by_date.update(
                            {
                                menu_date: DatePublicationOutcome(
                                    menu_date=menu_date,
                                    status="blocked",
                                    kid_outcomes=[],
                                    phase="discovery",
                                    message=f"Could not discover Skylight recipes: {exc}",
                                )
                                for menu_date in snapshots
                            }
                        )
                    else:
                        recipes = {recipe.summary.strip(): recipe for recipe in all_recipes}
                        recipes_by_id = {recipe.id: recipe for recipe in all_recipes}
                        outcomes_by_date.update(
                            {
                                menu_date: self._publish_date(
                                    adapter,
                                    lunch_id,
                                    menu_date,
                                    rows,
                                    recipes,
                                    recipes_by_id,
                                )
                                for menu_date, rows in snapshots.items()
                            }
                        )
                try:
                    breakfast_outcomes = list(self._breakfast_publication.publish(claimed_dates, adapter))
                except Exception as exc:  # noqa: BLE001
                    breakfast_outcomes = _failed_breakfast(claimed_dates, f"Breakfast Publication failed: {exc}")
            finally:
                adapter.close()
            return PublicationResult(
                [outcomes_by_date[value.isoformat()] for value in requested_dates],
                breakfast_outcomes,
            )
        finally:
            self._release_dates(claimed_dates)

    def _claim_dates(self, dates: Sequence[date]) -> tuple[list[date], list[date]]:
        db_key = str(self._db_path.resolve())
        claimed: list[date] = []
        busy: list[date] = []
        with _publication_lock:
            for value in dates:
                key = (db_key, value.isoformat())
                if key in _active_publications:
                    busy.append(value)
                else:
                    _active_publications.add(key)
                    claimed.append(value)
        return claimed, busy

    def _release_dates(self, dates: Sequence[date]) -> None:
        db_key = str(self._db_path.resolve())
        with _publication_lock:
            for value in dates:
                _active_publications.discard((db_key, value.isoformat()))

    def _publish_date(
        self,
        adapter: SkylightAdapter,
        lunch_id: str,
        menu_date: str,
        snapshots: list[FrozenSelection],
        recipes: dict[str, SkylightRecipe],
        recipes_by_id: dict[str, SkylightRecipe],
    ) -> DatePublicationOutcome:
        owned_prefixes = tuple(f"{snapshot.kid_prefix} " for snapshot in snapshots)
        owned_ids = {snapshot.sent_sitting_id for snapshot in snapshots if snapshot.sent_sitting_id}
        owned_sittings = []
        try:
            lunch_sittings = adapter.list_lunch_sittings(menu_date, lunch_id)
        except Exception as exc:  # noqa: BLE001
            return DatePublicationOutcome(
                menu_date=menu_date,
                status="blocked",
                kid_outcomes=[],
                phase="discovery",
                message=f"Could not discover existing Skylight sittings: {exc}",
            )
        for sitting in lunch_sittings:
            recipe = recipes_by_id.get(sitting.meal_recipe_id)
            summary = recipe.summary.strip() if recipe is not None else ""
            if sitting.id in owned_ids or summary.startswith(owned_prefixes):
                owned_sittings.append(sitting)
        deleted_sitting_ids: list[str] = []
        for sitting in owned_sittings:
            sitting_id = sitting.id
            try:
                adapter.delete_sitting(sitting_id, menu_date)
                deleted_sitting_ids.append(sitting_id)
            except Exception as exc:  # noqa: BLE001
                try:
                    publication_persistence.clear_removed_sitting_state(
                        self._db_path, menu_date, deleted_sitting_ids
                    )
                except Exception as persistence_exc:  # noqa: BLE001
                    return DatePublicationOutcome(
                        menu_date=menu_date,
                        status="partial",
                        kid_outcomes=[],
                        deleted=len(deleted_sitting_ids),
                        phase="persistence",
                        message=(
                            f"Could not remove an Owned Skylight Sitting: {exc}; "
                            f"could not persist successful removals: {persistence_exc}"
                        ),
                    )
                return DatePublicationOutcome(
                    menu_date=menu_date,
                    status="blocked",
                    kid_outcomes=[],
                    deleted=len(deleted_sitting_ids),
                    phase="removal",
                    message=f"Could not remove an Owned Skylight Sitting: {exc}",
                )

        kid_outcomes: list[KidPublicationOutcome] = []
        for snapshot in snapshots:
            if snapshot.selection == MAKE_AT_HOME:
                kid_outcomes.append(
                    KidPublicationOutcome(
                        kid_id=snapshot.kid_id,
                        kid_name=snapshot.kid_name,
                        selection=snapshot.selection,
                        status="make_at_home",
                    )
                )
                continue

            summary = f"{snapshot.kid_prefix} {snapshot.selection}"
            recipe = recipes.get(summary)
            if recipe is None:
                try:
                    recipe = adapter.create_recipe(
                        summary,
                        f"{snapshot.selection} (from school menu)",
                        lunch_id,
                    )
                except Exception as exc:  # noqa: BLE001
                    kid_outcomes.append(
                        KidPublicationOutcome(
                            kid_id=snapshot.kid_id,
                            kid_name=snapshot.kid_name,
                            selection=snapshot.selection,
                            status="failed",
                            phase="recipe_creation",
                            message=str(exc),
                        )
                    )
                    continue
                recipes[summary] = recipe
                recipes_by_id[recipe.id] = recipe
            try:
                sitting = adapter.create_sitting(menu_date, lunch_id, recipe.id)
            except Exception as exc:  # noqa: BLE001
                kid_outcomes.append(
                    KidPublicationOutcome(
                        kid_id=snapshot.kid_id,
                        kid_name=snapshot.kid_name,
                        selection=snapshot.selection,
                        status="failed",
                        phase="sitting_creation",
                        message=str(exc),
                    )
                )
                continue
            kid_outcomes.append(
                KidPublicationOutcome(
                    kid_id=snapshot.kid_id,
                    kid_name=snapshot.kid_name,
                    selection=snapshot.selection,
                    status="published",
                    sitting_id=sitting.id,
                )
            )

        try:
            persisted_kid_ids = publication_persistence.record_publication_state(
                self._db_path, menu_date, kid_outcomes, snapshots
            )
        except Exception as exc:  # noqa: BLE001
            return DatePublicationOutcome(
                menu_date=menu_date,
                status="partial",
                kid_outcomes=kid_outcomes,
                deleted=len(deleted_sitting_ids),
                phase="persistence",
                message=f"persistence({menu_date}): {exc}",
            )
        changed_kid_ids = {outcome.kid_id for outcome in kid_outcomes} - persisted_kid_ids
        if changed_kid_ids:
            kid_outcomes = [
                replace(
                    outcome,
                    status="failed",
                    phase="concurrency",
                    message="Selection changed while publication was in progress; it remains unpublished.",
                )
                if outcome.kid_id in changed_kid_ids
                else outcome
                for outcome in kid_outcomes
            ]
        status: DatePublicationStatus = (
            "published" if all(outcome.status != "failed" for outcome in kid_outcomes) else "partial"
        )
        return DatePublicationOutcome(
            menu_date=menu_date,
            status=status,
            kid_outcomes=kid_outcomes,
            deleted=len(deleted_sitting_ids),
        )


def _failed_breakfast(dates: Sequence[date], message: str) -> list[BreakfastDateOutcome]:
    return [BreakfastDateOutcome(menu_date=value.isoformat(), status="failed", message=message) for value in dates]
