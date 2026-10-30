"""Concrete Skylight adapter for Meal-plan Publication."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date as date_cls
from datetime import timedelta
from typing import Any

from dotenv import load_dotenv
from pyskylight import SkylightClient

from lunch_planner.publication.models import SkylightRecipe, SkylightSitting

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_env_loaded = False


def _load_env() -> None:
    global _env_loaded
    if not _env_loaded:
        load_dotenv(os.path.join(BACKEND_DIR, ".env"))
        _env_loaded = True


@dataclass(frozen=True)
class SkylightCredentials:
    """Everything needed to reach Skylight. Never leaves this module intact."""

    email: str
    password: str
    frame_id: str
    base_url: str

    def published(self) -> dict[str, str]:
        """The only Skylight configuration a route may return.

        The password is deliberately absent: narrowing happens here rather
        than at each call site, so no caller can widen it back.
        """
        return {"email": self.email, "frame_id": self.frame_id}


def skylight_credentials() -> SkylightCredentials:
    """Load Skylight credentials from the environment."""
    _load_env()
    return SkylightCredentials(
        email=os.environ.get("SKYLIGHT_EMAIL", "").strip(),
        password=os.environ.get("SKYLIGHT_PASSWORD", "").strip(),
        frame_id=os.environ.get("SKYLIGHT_FRAME_ID", "").strip(),
        base_url=os.environ.get("SKYLIGHT_BASE_URL", "https://app.ourskylight.com").strip(),
    )


def published_skylight_config() -> dict[str, str]:
    """Skylight configuration safe to put in an API response."""
    return skylight_credentials().published()


def skylight_frame_id() -> str:
    """Return the configured frame identifier without exposing credentials."""
    return skylight_credentials().frame_id


def default_skylight_adapter() -> PyskylightAdapter | None:
    """Return a configured Skylight adapter if credentials are present, else None."""
    try:
        frame_id = skylight_frame_id()
        creds = skylight_credentials()
        if not frame_id or not creds.email or not creds.password:
            return None
        return PyskylightAdapter(skylight_login(), frame_id)
    except Exception:  # noqa: BLE001
        return None


def skylight_login() -> SkylightClient:
    """Open a Skylight client, retrying once after a stale cached token."""
    credentials = skylight_credentials()
    if not credentials.email or not credentials.password:
        raise RuntimeError("SKYLIGHT_EMAIL and SKYLIGHT_PASSWORD must be set in .env")
    try:
        return SkylightClient.login(
            credentials.email, credentials.password, base_url=credentials.base_url
        )
    except Exception:  # noqa: BLE001
        token_path = os.path.expanduser("~/.cache/pyskylight/token.json")
        if os.path.exists(token_path):
            try:
                os.remove(token_path)
            except Exception:  # noqa: BLE001
                pass
        return SkylightClient.login(
            credentials.email, credentials.password, base_url=credentials.base_url
        )


def _sitting_falls_on_date(sitting: Any, menu_date: str) -> bool:
    return menu_date in sitting.dates


def _extract_notes(sitting: Any) -> str:
    """Extract notes string safely from various pyskylight sitting objects.

    Args:
        sitting: Raw sitting object or model returned by pyskylight.

    Returns:
        The extracted notes string, or an empty string if not present.
    """
    if hasattr(sitting, "note") and sitting.note is not None:
        return str(sitting.note)
    if hasattr(sitting, "notes") and sitting.notes is not None:
        return str(sitting.notes)
    if hasattr(sitting, "attr"):
        return str(sitting.attr("note") or sitting.attr("notes") or "")
    if hasattr(sitting, "attributes") and isinstance(sitting.attributes, dict):
        return str(sitting.attributes.get("note") or sitting.attributes.get("notes") or "")
    return ""


class PyskylightAdapter:
    """Translate pyskylight behavior into the publication adapter seam."""

    def __init__(self, client: Any, frame_id: str) -> None:
        self._client = client
        self._frame_id = frame_id

    def resolve_lunch_category_id(self) -> str | None:
        for category in self._client.list_meal_categories(self._frame_id):
            if (category.label or "").lower() == "lunch":
                return str(category.id)
        return None

    def resolve_breakfast_category_id(self) -> str | None:
        """Find the ID of the 'Breakfast' meal category on this frame.

        Returns:
            The category ID string if found, or None.
        """
        for category in self._client.list_meal_categories(self._frame_id):
            if (category.label or "").lower() == "breakfast":
                return str(category.id)
        return None

    def list_recipes(self) -> list[SkylightRecipe]:
        return [
            SkylightRecipe(id=str(recipe.id), summary=(recipe.summary or "").strip())
            for recipe in self._client.list_recipes(self._frame_id)
        ]

    def _list_sittings_for_category(self, menu_date: str, category_id: str) -> list[SkylightSitting]:
        """Fetch all sittings on a specific date matching the given category ID.

        Args:
            menu_date: ISO 8601 string date (YYYY-MM-DD).
            category_id: Skylight meal category ID to filter by.

        Returns:
            List of normalized SkylightSitting objects belonging to the category on that date.

        Raises:
            RuntimeError: If querying sittings from Skylight fails.
        """
        query_max = (date_cls.fromisoformat(menu_date) + timedelta(days=1)).isoformat()
        try:
            sittings = self._client.list_sittings(
                self._frame_id,
                date_min=menu_date,
                date_max=query_max,
            )
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"list_sittings({menu_date}): {exc}") from exc
        return [
            SkylightSitting(
                id=str(sitting.id),
                meal_recipe_id=str(sitting.meal_recipe_id or ""),
                notes=_extract_notes(sitting),
            )
            for sitting in sittings
            if str(sitting.meal_category_id) == str(category_id)
            and _sitting_falls_on_date(sitting, menu_date)
        ]

    def list_lunch_sittings(self, menu_date: str, lunch_id: str) -> list[SkylightSitting]:
        return self._list_sittings_for_category(menu_date, lunch_id)

    def list_breakfast_sittings(self, menu_date: str, breakfast_id: str) -> list[SkylightSitting]:
        """List all breakfast meal sittings scheduled on a given date.

        Args:
            menu_date: ISO 8601 string date (YYYY-MM-DD).
            breakfast_id: Skylight category ID for Breakfast.

        Returns:
            List of SkylightSitting instances scheduled for breakfast on that date.
        """
        return self._list_sittings_for_category(menu_date, breakfast_id)

    def delete_sitting(self, sitting_id: str, menu_date: str) -> None:
        self._client.delete_sitting(self._frame_id, sitting_id, menu_date)

    def create_recipe(self, summary: str, description: str, category_id: str) -> SkylightRecipe:
        recipe = self._client.create_recipe(
            self._frame_id,
            summary=summary,
            description=description,
            meal_category_id=category_id,
        )
        return SkylightRecipe(id=str(recipe.id), summary=(recipe.summary or "").strip())

    def create_sitting(
        self,
        menu_date: str,
        category_id: str,
        recipe_id: str,
        notes: str = "",
    ) -> SkylightSitting:
        extra = {"note": notes, "notes": notes} if notes else None
        sitting = self._client.create_sitting(
            self._frame_id,
            date=menu_date,
            meal_category_id=category_id,
            meal_recipe_id=recipe_id,
            extra=extra,
        )
        return SkylightSitting(
            id=str(sitting.id),
            meal_recipe_id=str(getattr(sitting, "meal_recipe_id", None) or recipe_id),
            notes=_extract_notes(sitting) or notes,
        )

    def update_sitting(
        self,
        sitting_id: str,
        menu_date: str,
        recipe_id: str,
        notes: str = "",
    ) -> SkylightSitting:
        """Update an existing sitting's recipe and notes on Skylight.

        Args:
            sitting_id: ID of the sitting to update.
            menu_date: ISO 8601 string date of the sitting (YYYY-MM-DD).
            recipe_id: ID of the target recipe.
            notes: Notes string to set on the sitting (defaults to empty).

        Returns:
            The updated SkylightSitting object.
        """
        try:
            fields: dict[str, Any] = {"meal_recipe_id": recipe_id}
            if notes:
                fields["note"] = notes
                fields["notes"] = notes
            sitting = self._client.update_sitting(
                self._frame_id,
                sitting_id,
                **fields,
            )
            return SkylightSitting(
                id=str(sitting.id),
                meal_recipe_id=str(getattr(sitting, "meal_recipe_id", recipe_id) or recipe_id),
                notes=_extract_notes(sitting) or notes,
            )
        except Exception:
            # Skylight PATCH meals/sittings/{id} returns 404; delete instance and re-create
            try:
                self.delete_sitting(sitting_id, menu_date)
            except Exception:  # noqa: BLE001
                pass
            category_id = self.resolve_breakfast_category_id() or ""
            return self.create_sitting(menu_date, category_id, recipe_id, notes)

    def close(self) -> None:
        self._client.close()
