"""SchoolCafe HTTP retrieval and response parsing."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import date
from typing import Any

from lunch_planner.menu_catalog.display import clean_menu_description
from lunch_planner.school_menu.models import DayMenu, MenuItem, SchoolCafeConfig, get_week_dates

BASE_URL = "https://webapis.schoolcafe.com/api/CalendarView/GetWeeklyMenuitemsByGrade"


def build_url(config: SchoolCafeConfig, target_date: date) -> str:
    """Build the SchoolCafe weekly-menu URL for one Monday-aligned request."""
    return (
        f"{BASE_URL}"
        f"?SchoolId={config.school_id}"
        f"&ServingDate={target_date.strftime('%m/%d/%Y')}"
        f"&ServingLine={urllib.parse.quote(config.serving_line)}"
        f"&MealType={config.meal_type}"
        f"&Grade={config.grade}"
        f"&PersonId=null"
    )


def fetch_weekly_menu(config: SchoolCafeConfig, target_date: date) -> dict[str, Any]:
    """Retrieve the raw SchoolCafe weekly payload."""
    url = build_url(config, target_date)
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=15) as response:
        payload = response.read().decode("utf-8")
    return json.loads(payload)


def date_key(value: date) -> str:
    """Return the SchoolCafe date-key format for a school date."""
    return f"{value.month}/{value.day}/{value.year}"


def _is_valid_menu_item(description: str, category: str) -> bool:
    """Determine whether a menu item description and category should be included.

    Args:
        description: Cleaned item description string.
        category: Category string from SchoolCafé.

    Returns:
        True if the item is non-empty, published, and not an excluded breakfast side; False otherwise.
    """
    if not description or "not been published" in description.lower():
        return False
    category_upper = category.upper()
    if "BREAKFAST" in category_upper and category_upper != "BREAKFAST ENTREE":
        return False
    return True


def _to_menu_item(item_data: Any, fallback_category: str = "") -> MenuItem | None:
    """Extract and validate a MenuItem from raw dictionary data.

    Args:
        item_data: Raw item dictionary from SchoolCafé payload.
        fallback_category: Category name to use if not present in item_data.

    Returns:
        A validated MenuItem, or None if the item is invalid or excluded.
    """
    if not isinstance(item_data, dict):
        return None
    raw_desc = str(item_data.get("MenuItemDescription", "")).strip()
    description = clean_menu_description(raw_desc)
    category = str(item_data.get("Category", fallback_category)).strip()
    if not _is_valid_menu_item(description, category):
        return None
    return MenuItem(description=description, category=category)


def extract_items(entries: Any) -> list[MenuItem]:
    """Flatten either supported SchoolCafe response shape into source Menu items.

    Args:
        entries: Raw entries list or dict from SchoolCafé JSON response.

    Returns:
        List of cleaned MenuItem instances with sides excluded for breakfast.
    """
    items: list[MenuItem] = []
    if isinstance(entries, list):
        for entry in entries:
            item = _to_menu_item(entry)
            if item is not None:
                items.append(item)
    elif isinstance(entries, dict):
        for category, section_items in entries.items():
            if not isinstance(section_items, list):
                continue
            category_str = str(category).strip()
            for entry in section_items:
                item = _to_menu_item(entry, fallback_category=category_str)
                if item is not None:
                    items.append(item)
    return items


def get_weekly_items(config: SchoolCafeConfig, reference: date) -> list[DayMenu]:
    """Retrieve and parse the Monday-through-Friday SchoolCafe week containing `reference`."""
    week_dates = get_week_dates(reference)
    payload = fetch_weekly_menu(config, week_dates[0])
    return [DayMenu(date=value, items=extract_items(payload.get(date_key(value)))) for value in week_dates]
