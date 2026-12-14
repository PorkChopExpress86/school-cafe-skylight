"""The Skylight adapter seam and its pyskylight implementation."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date as date_cls
from datetime import timedelta
from typing import Any, Protocol

from dotenv import load_dotenv
from pyskylight import SkylightClient

from lunch_planner.publication.models import SkylightRecipe, SkylightSitting
from lunch_planner.school_menu.models import Meal

SKYLIGHT_NOT_CONFIGURED_MESSAGE = (
    "Skylight is not configured: set SKYLIGHT_EMAIL, SKYLIGHT_PASSWORD and SKYLIGHT_FRAME_ID in .env."
)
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

    @property
    def complete(self) -> bool:
        """Whether email, password, and frame are all known: the one rule for a configured Skylight Connection."""
        return bool(self.email and self.password and self.frame_id)

    def published(self) -> dict[str, str]:
        """The only Skylight configuration a route may return.

        The password is deliberately absent: narrowing happens here rather
        than at each call site, so no caller can widen it back.
        """
        return {"email": self.email, "frame_id": self.frame_id}


def _skylight_credentials() -> SkylightCredentials:
    """Load Skylight credentials from the environment."""
    _load_env()
    return SkylightCredentials(
        email=os.environ.get("SKYLIGHT_EMAIL", "").strip(),
        password=os.environ.get("SKYLIGHT_PASSWORD", "").strip(),
        frame_id=os.environ.get("SKYLIGHT_FRAME_ID", "").strip(),
        base_url=os.environ.get("SKYLIGHT_BASE_URL", "https://app.ourskylight.com").strip(),
    )


def _login(credentials: SkylightCredentials) -> SkylightClient:
    """Open a Skylight client, retrying once after a stale cached token."""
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
    """Return a sitting's note text, or an empty string when it has none."""
    if hasattr(sitting, "note") and sitting.note is not None:
        return str(sitting.note)
    if hasattr(sitting, "notes") and sitting.notes is not None:
        return str(sitting.notes)
    if hasattr(sitting, "attr"):
        return str(sitting.attr("note") or sitting.attr("notes") or "")
    if hasattr(sitting, "attributes") and isinstance(sitting.attributes, dict):
        return str(sitting.attributes.get("note") or sitting.attributes.get("notes") or "")
    return ""


class SkylightAdapter(Protocol):
    """External seam through which Meal-plan and Breakfast Publication write to Skylight."""

    def resolve_category_id(self, meal: Meal) -> str | None: ...

    def list_recipes(self) -> list[SkylightRecipe]: ...

    def list_sittings(self, menu_date: str, category_id: str) -> list[SkylightSitting]: ...

    def delete_sitting(self, sitting_id: str, menu_date: str) -> None: ...

    def create_recipe(self, summary: str, description: str, category_id: str) -> SkylightRecipe: ...

    def create_sitting(
        self,
        menu_date: str,
        category_id: str,
        recipe_id: str,
        notes: str = "",
    ) -> SkylightSitting: ...

    def close(self) -> None: ...


class SkylightConnection(Protocol):
    """The family's Skylight account and frame: whether it is configured, what a route may show, and sessions."""

    @property
    def configured(self) -> bool:
        """Whether Skylight login credentials and the frame identifier are present."""
        ...

    def published(self) -> dict[str, str]:
        """The only Skylight configuration a route may return: never the password."""
        ...

    def open(self) -> SkylightAdapter:
        """Open one Skylight session; the caller closes it."""
        ...


class PyskylightConnection:
    """The production Skylight Connection, read from the environment; credentials never leave this module."""

    @property
    def configured(self) -> bool:
        return _skylight_credentials().complete

    def published(self) -> dict[str, str]:
        return _skylight_credentials().published()

    def open(self) -> SkylightAdapter:
        credentials = _skylight_credentials()
        if not credentials.complete:
            raise RuntimeError(SKYLIGHT_NOT_CONFIGURED_MESSAGE)
        return PyskylightAdapter(_login(credentials), credentials.frame_id)


class PyskylightAdapter:
    """Translate pyskylight behavior into the publication adapter seam."""

    def __init__(self, client: Any, frame_id: str) -> None:
        self._client = client
        self._frame_id = frame_id

    def resolve_category_id(self, meal: Meal) -> str | None:
        for category in self._client.list_meal_categories(self._frame_id):
            if (category.label or "").lower() == meal.value:
                return str(category.id)
        return None

    def list_recipes(self) -> list[SkylightRecipe]:
        return [
            SkylightRecipe(id=str(recipe.id), summary=(recipe.summary or "").strip())
            for recipe in self._client.list_recipes(self._frame_id)
        ]

    def list_sittings(self, menu_date: str, category_id: str) -> list[SkylightSitting]:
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

    def close(self) -> None:
        self._client.close()
