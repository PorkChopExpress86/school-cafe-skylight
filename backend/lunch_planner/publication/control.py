"""Route-facing control for Meal-plan Publication and refreshed planner readback."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from pathlib import Path

from lunch_planner.planner.readback import PlannerReadback
from lunch_planner.publication.breakfast_publisher import (
    BreakfastPublication,
    BreakfastPublicationSummary,
    skipped_not_configured,
)
from lunch_planner.publication.models import PublicationControlResult, project_publication
from lunch_planner.publication.publisher import MealPlanPublisher
from lunch_planner.publication.skylight_adapter import SKYLIGHT_NOT_CONFIGURED_MESSAGE, SkylightConnection
from lunch_planner.school_clock import SchoolClock


class PublicationControl:
    """Coordinate one or more dates through the existing Meal-plan Publication seam."""

    def __init__(
        self,
        db_path: Path,
        skylight: SkylightConnection,
        breakfast_publication: BreakfastPublication,
        clock: SchoolClock,
    ) -> None:
        self._db_path = db_path
        self._skylight = skylight
        self._breakfast_publication = breakfast_publication
        self._clock = clock

    def publish(self, dates: Iterable[date]) -> PublicationControlResult:
        requested_dates = list(dates)
        date_values = [value.isoformat() for value in requested_dates]
        readback = PlannerReadback.read(self._db_path, date_values)
        try:
            if not self._skylight.configured:
                return PublicationControlResult(
                    date_results=[],
                    day_totals=readback.day_totals,
                    day_sent=readback.day_sent,
                    history=readback.history,
                    breakfast=BreakfastPublicationSummary.of(skipped_not_configured(requested_dates)),
                    error=SKYLIGHT_NOT_CONFIGURED_MESSAGE,
                )
            publisher = MealPlanPublisher(
                self._db_path,
                self._skylight.open,
                self._breakfast_publication,
                self._clock,
            )
            publication = publisher.publish(requested_dates)
            readback = PlannerReadback.read(self._db_path, date_values)
        except Exception as exc:  # noqa: BLE001
            return PublicationControlResult(
                date_results=[],
                day_totals=readback.day_totals,
                day_sent=readback.day_sent,
                history=readback.history,
                breakfast=BreakfastPublicationSummary(
                    failed=len(requested_dates),
                    first_error="not published because lunch publishing failed",
                ),
                error=f"{type(exc).__name__}: {exc}",
            )
        return PublicationControlResult(
            project_publication(publication),
            readback.day_totals,
            readback.day_sent,
            readback.history,
            BreakfastPublicationSummary.of(publication.breakfast_outcomes),
        )
