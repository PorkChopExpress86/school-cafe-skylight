"""Tests for the Skylight configuration seam.

Credentials and the published view are two interfaces behind one seam: the
password is needed to log in and must never reach a route response.
"""

from __future__ import annotations

import json

import pytest

from lunch_planner.publication import skylight_adapter
from lunch_planner.publication.skylight_adapter import PyskylightConnection, SkylightCredentials


class TestPublishedView:
    def test_published_view_carries_only_email_and_frame_id(self):
        credentials = SkylightCredentials(
            email="parent@example.com",
            password="hunter2",
            frame_id="frame-1",
            base_url="https://app.ourskylight.com",
        )
        assert credentials.published() == {
            "email": "parent@example.com",
            "frame_id": "frame-1",
        }

    def test_published_view_omits_the_password_even_when_set(self):
        credentials = SkylightCredentials(
            email="parent@example.com",
            password="hunter2",
            frame_id="frame-1",
            base_url="",
        )
        assert "hunter2" not in json.dumps(credentials.published())


class TestWeekPayload:
    def test_week_response_never_carries_the_skylight_password(self, client):
        """The fixture's credentials carry a password; the wire must not."""
        response = client.get("/api/week")
        assert response.status_code == 200
        assert "secret" not in response.text

    def test_week_response_still_reports_email_and_frame_id(self, client):
        payload = client.get("/api/week").json()
        assert payload["skylight_cfg"] == {
            "email": "test@example.com",
            "frame_id": "frame-1",
        }


class TestProductionConnection:
    @pytest.fixture
    def complete_env(self, monkeypatch):
        monkeypatch.setattr(skylight_adapter, "_env_loaded", True)
        monkeypatch.setenv("SKYLIGHT_EMAIL", "parent@example.com")
        monkeypatch.setenv("SKYLIGHT_PASSWORD", "hunter2")
        monkeypatch.setenv("SKYLIGHT_FRAME_ID", "frame-1")

    def test_configured_when_email_password_and_frame_are_all_set(self, complete_env):
        assert PyskylightConnection().configured is True

    @pytest.mark.parametrize("missing", ["SKYLIGHT_EMAIL", "SKYLIGHT_PASSWORD", "SKYLIGHT_FRAME_ID"])
    def test_not_configured_and_refuses_a_session_when_a_setting_is_missing(self, complete_env, monkeypatch, missing):
        monkeypatch.setenv(missing, "")
        connection = PyskylightConnection()

        assert connection.configured is False
        with pytest.raises(RuntimeError) as refused:
            connection.open()  # The login tripwire would raise first if this reached Skylight.
        assert str(refused.value) == (
            "Skylight is not configured: set SKYLIGHT_EMAIL, SKYLIGHT_PASSWORD and SKYLIGHT_FRAME_ID in .env."
        )
        assert "hunter2" not in str(refused.value)
