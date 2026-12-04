"""Behavior tests for the SchoolCafe inspection command-line adapter."""

from __future__ import annotations

from lunch_planner.school_menu.school_cafe_adapter import build_url
from tools import school_menu_inspect


def test_main_prints_the_formatted_week_from_the_school_menu_source(monkeypatch, capsys) -> None:
    menu = {
        "8/24/2026": [
            {"MenuItemDescription": "CHEESE PIZZA", "Category": "LUNCH ENTREE"},
        ]
    }
    monkeypatch.setattr(school_menu_inspect, "fetch_weekly_menu", lambda _config, _meal, _date: menu)

    result = school_menu_inspect.main(["--school-id", "school-1", "--date", "2026-08-24"])

    captured = capsys.readouterr()
    assert result == 0
    assert "Week of Aug 24 - Aug 28, 2026" in captured.out
    assert "  - Cheese Pizza" in captured.out


def _requested_url(monkeypatch, argv: list[str]) -> str:
    """Run the inspect tool offline and return the SchoolCafe URL it requested."""
    requested: list[str] = []

    def fetch_weekly_menu(config, meal, target_date):
        requested.append(build_url(config, meal, target_date))
        return {}

    monkeypatch.setattr(school_menu_inspect, "fetch_weekly_menu", fetch_weekly_menu)
    assert school_menu_inspect.main(["--school-id", "school-1", "--date", "2026-08-24", *argv]) == 0
    return requested[0]


def test_main_requests_lunch_by_default(monkeypatch, capsys) -> None:
    url = _requested_url(monkeypatch, [])

    assert "MealType=Lunch" in url
    assert "ServingLine=TD%20Lunch%20Elementary" in url


def test_main_requests_the_breakfast_meal_on_the_breakfast_serving_line(monkeypatch, capsys) -> None:
    url = _requested_url(monkeypatch, ["--meal", "breakfast"])

    assert "MealType=Breakfast" in url
    assert "ServingLine=Breakfast%20-%20ELE" in url
    assert "Serving Line: Breakfast - ELE | Meal: breakfast" in capsys.readouterr().out


def test_main_serving_line_overrides_the_meal_default(monkeypatch, capsys) -> None:
    url = _requested_url(monkeypatch, ["--meal", "breakfast", "--serving-line", "Breakfast - MID"])

    assert "MealType=Breakfast" in url
    assert "ServingLine=Breakfast%20-%20MID" in url
