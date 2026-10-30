"""Tests for SchoolCafe adapter configuration, breakfast support, and URL construction."""

from __future__ import annotations

from datetime import date

from lunch_planner.school_menu.models import SchoolCafeConfig
from lunch_planner.school_menu.school_cafe_adapter import build_url
from lunch_planner.school_menu.source import load_school_menu_config


def test_school_cafe_config_breakfast_defaults() -> None:
    config = SchoolCafeConfig("school-1")
    assert config.serving_line == "TD Lunch Elementary"
    assert config.meal_type == "Lunch"
    assert config.breakfast_serving_line == "Breakfast - ELE"

    breakfast_config = config.for_breakfast()
    assert breakfast_config.school_id == "school-1"
    assert breakfast_config.serving_line == "Breakfast - ELE"
    assert breakfast_config.meal_type == "Breakfast"
    assert breakfast_config.grade == config.grade


def test_build_url_for_breakfast_config() -> None:
    config = SchoolCafeConfig("1234").for_breakfast()
    url = build_url(config, date(2026, 8, 24))

    assert "SchoolId=1234" in url
    assert "ServingDate=08/24/2026" in url
    assert "ServingLine=Breakfast%20-%20ELE" in url
    assert "MealType=Breakfast" in url


def test_load_school_menu_config_reads_breakfast_serving_line(monkeypatch) -> None:
    monkeypatch.setenv("SCHOOL_ID", "5678")
    monkeypatch.setenv("SCHOOL_CAFE_BREAKFAST_SERVING_LINE", "Custom Breakfast Line")

    config = load_school_menu_config()
    assert config is not None
    assert config.school_id == "5678"
    assert config.breakfast_serving_line == "Custom Breakfast Line"

    breakfast_config = config.for_breakfast()
    assert breakfast_config.serving_line == "Custom Breakfast Line"
    assert breakfast_config.meal_type == "Breakfast"


def test_load_school_menu_config_ignores_unsupported_serving_line_env(monkeypatch) -> None:
    monkeypatch.setenv("SCHOOL_ID", "5678")
    monkeypatch.delenv("SCHOOL_CAFE_BREAKFAST_SERVING_LINE", raising=False)
    monkeypatch.setenv("SCHOOL_BREAKFAST_SERVING_LINE", "Wrong Breakfast Line")

    config = load_school_menu_config()
    assert config is not None
    assert config.breakfast_serving_line == "Breakfast - ELE"

