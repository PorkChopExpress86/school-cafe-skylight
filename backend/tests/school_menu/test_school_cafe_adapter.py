"""Tests for SchoolCafe adapter configuration and per-Meal request construction."""

from __future__ import annotations

from datetime import date

from lunch_planner.school_menu.models import Meal, SchoolCafeConfig
from lunch_planner.school_menu.school_cafe_adapter import build_url
from lunch_planner.school_menu.source import load_school_menu_config


def test_build_url_for_lunch_requests_the_lunch_meal_on_the_lunch_serving_line() -> None:
    url = build_url(SchoolCafeConfig("1234"), Meal.LUNCH, date(2026, 8, 24))

    assert "SchoolId=1234" in url
    assert "ServingDate=08/24/2026" in url
    assert "ServingLine=TD%20Lunch%20Elementary" in url
    assert "MealType=Lunch" in url
    assert "Grade=02" in url


def test_build_url_for_breakfast_requests_the_breakfast_meal_on_the_breakfast_serving_line() -> None:
    url = build_url(SchoolCafeConfig("1234"), Meal.BREAKFAST, date(2026, 8, 24))

    assert "SchoolId=1234" in url
    assert "ServingDate=08/24/2026" in url
    assert "ServingLine=Breakfast%20-%20ELE" in url
    assert "MealType=Breakfast" in url


def test_build_url_honours_configured_serving_lines() -> None:
    config = SchoolCafeConfig("1234", lunch_serving_line="Lunch Line", breakfast_serving_line="Morning Line")

    assert "ServingLine=Lunch%20Line" in build_url(config, Meal.LUNCH, date(2026, 8, 24))
    assert "ServingLine=Morning%20Line" in build_url(config, Meal.BREAKFAST, date(2026, 8, 24))


def test_load_school_menu_config_reads_both_serving_lines(monkeypatch) -> None:
    monkeypatch.setenv("SCHOOL_ID", "5678")
    monkeypatch.setenv("SCHOOL_SERVING_LINE", "Custom Lunch Line")
    monkeypatch.setenv("SCHOOL_CAFE_BREAKFAST_SERVING_LINE", "Custom Breakfast Line")

    config = load_school_menu_config()

    assert config == SchoolCafeConfig(
        "5678", lunch_serving_line="Custom Lunch Line", breakfast_serving_line="Custom Breakfast Line"
    )


def test_load_school_menu_config_ignores_school_meal_type(monkeypatch) -> None:
    monkeypatch.setenv("SCHOOL_ID", "5678")
    monkeypatch.delenv("SCHOOL_SERVING_LINE", raising=False)
    monkeypatch.delenv("SCHOOL_CAFE_BREAKFAST_SERVING_LINE", raising=False)
    monkeypatch.setenv("SCHOOL_MEAL_TYPE", "Breakfast")

    config = load_school_menu_config()

    assert config == SchoolCafeConfig("5678")
    assert config is not None
    assert "MealType=Lunch" in build_url(config, Meal.LUNCH, date(2026, 8, 24))


def test_load_school_menu_config_ignores_unsupported_serving_line_env(monkeypatch) -> None:
    monkeypatch.setenv("SCHOOL_ID", "5678")
    monkeypatch.delenv("SCHOOL_CAFE_BREAKFAST_SERVING_LINE", raising=False)
    monkeypatch.setenv("SCHOOL_BREAKFAST_SERVING_LINE", "Wrong Breakfast Line")

    config = load_school_menu_config()
    assert config is not None
    assert config.breakfast_serving_line == "Breakfast - ELE"
