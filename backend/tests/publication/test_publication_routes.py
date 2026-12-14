"""Meal-plan Publication through the /api/send-day and /api/send-week routes.

Ownership of Owned Skylight Sittings is tested at the Meal-plan Publication seam; these
tests cover what only the routes add: payloads, Planner Readback, history, and sessions.
"""

from __future__ import annotations

from conftest import ENTREES, MENU_DATE

from lunch_planner.planner.models import MAKE_AT_HOME


def pick(client, kid_id, selection, menu_date=MENU_DATE):
    response = client.post(
        "/api/select",
        json={"kid_id": kid_id, "menu_date": menu_date, "selection": selection},
    )
    assert response.status_code == 200
    return response


def send_day(client, menu_date=MENU_DATE):
    return client.post("/api/send-day", json={"menu_date": menu_date})


class TestDayPublication:
    def test_creates_a_sitting_per_kid(self, client, skylight, kid_ids):
        pick(client, kid_ids["Parker"], ENTREES[0])
        pick(client, kid_ids["Kylee"], ENTREES[1])

        result = send_day(client)

        assert result.status_code == 200
        assert result.json()["ok"] is True
        assert skylight.summaries() == ["K- Hot Dog", "P- Cheese Pizza"]

    def test_send_returns_updated_counts_and_history(self, client, skylight, kid_ids):
        """After sending, the response includes day counts and history so
        the SPA can refresh without a second round-trip."""
        pick(client, kid_ids["Parker"], ENTREES[0])

        data = send_day(client).json()

        # Parker picked an entree; Kylee defaults to make-at-home on send.
        assert data["day_totals"][MENU_DATE] == 2
        assert data["day_sent"][MENU_DATE] == 1
        assert any(h["action"] == "Sent to Skylight" for h in data["history"])

    def test_the_skylight_session_is_always_closed(self, client, skylight, kid_ids):
        skylight.fail("create_recipe", "P- Cheese Pizza")
        pick(client, kid_ids["Parker"], ENTREES[0])

        send_day(client)

        assert skylight.closed is True


class TestUnpickedKidsDefaultToMakeAtHome:
    """An unattended send must never invent a meal nobody chose."""

    def test_a_kid_with_no_selection_gets_no_sitting(self, client, skylight, kid_ids):
        pick(client, kid_ids["Parker"], ENTREES[0])  # Kylee never picked

        result = send_day(client).json()

        assert skylight.summaries() == ["P- Cheese Pizza"]
        statuses = {r["kid_name"]: r["status"] for r in result["results"]}
        assert statuses == {"Parker": "sent", "Kylee": "skipped"}

    def test_the_default_is_recorded_as_make_at_home(self, app_module, client, skylight, kid_ids):
        pick(client, kid_ids["Parker"], ENTREES[0])
        send_day(client)

        with app_module.get_db() as conn:
            row = conn.execute(
                "SELECT selection FROM selections WHERE kid_id = ? AND menu_date = ?",
                (kid_ids["Kylee"], MENU_DATE),
            ).fetchone()
        assert row["selection"] == MAKE_AT_HOME


class TestFailureReporting:
    def test_a_partial_failure_is_not_reported_as_success(self, client, skylight, kid_ids):
        skylight.fail("create_recipe", "K- Hot Dog")
        pick(client, kid_ids["Parker"], ENTREES[0])
        pick(client, kid_ids["Kylee"], ENTREES[1])

        result = send_day(client).json()

        assert result["ok"] is False
        assert len(result["errors"]) == 1
        statuses = {r["kid_name"]: r["status"] for r in result["results"]}
        assert statuses == {"Parker": "sent", "Kylee": "error"}
        assert skylight.summaries() == ["P- Cheese Pizza"]

    def test_history_records_only_confirmed_sends(self, app_module, client, skylight, kid_ids):
        skylight.fail("create_recipe", "K- Hot Dog")
        pick(client, kid_ids["Parker"], MAKE_AT_HOME)
        pick(client, kid_ids["Kylee"], ENTREES[1])

        send_day(client)

        with app_module.get_db() as conn:
            sent_rows = conn.execute(
                "SELECT kid_name FROM selection_history WHERE action = 'Sent to Skylight'"
            ).fetchall()
        # Parker was skipped (make-at-home), Kylee errored - neither was sent.
        assert sent_rows == []

    def test_history_records_a_successful_send(self, app_module, client, skylight, kid_ids):
        pick(client, kid_ids["Kylee"], ENTREES[1])

        send_day(client)

        with app_module.get_db() as conn:
            rows = conn.execute("SELECT kid_name FROM selection_history WHERE action = 'Sent to Skylight'").fetchall()
        assert [r["kid_name"] for r in rows] == ["Kylee"]

    def test_a_sitting_discovery_failure_aborts_the_date(self, client, skylight, kid_ids):
        """A list_sittings failure must abort, not silently create duplicates."""
        skylight.fail("list_sittings")
        pick(client, kid_ids["Parker"], ENTREES[0])

        result = send_day(client).json()

        assert result["ok"] is False
        assert "list_sittings" in result["message"]
        assert result["sent"] == 0
        assert skylight.sittings == []

    def test_missing_lunch_category_is_reported(self, client, skylight, kid_ids):
        del skylight.categories["Lunch"]
        pick(client, kid_ids["Parker"], ENTREES[0])

        result = send_day(client).json()

        assert result["ok"] is False
        assert "Lunch" in result["message"]


class TestDatabaseFailureIsolation:
    """A DB failure must not undo work Skylight already confirmed."""

    def test_a_failed_write_still_leaves_the_calendar_correct(self, app_module, client, skylight, kid_ids):
        pick(client, kid_ids["Parker"], ENTREES[0])
        send_day(client)
        [original] = skylight.sittings

        pick(client, kid_ids["Parker"], ENTREES[1])
        with app_module.get_db() as conn:
            conn.execute(
                """
                CREATE TRIGGER fail_publication_persistence
                BEFORE UPDATE OF sent_sitting_id ON selections
                BEGIN
                    SELECT RAISE(FAIL, 'simulated publication persistence failure');
                END
                """
            )
            conn.commit()
        result = send_day(client).json()

        assert result["ok"] is False
        assert any("persistence" in e for e in result["errors"])
        # The old sitting was still removed and the new one still created.
        assert original not in skylight.sittings
        assert skylight.summaries() == ["P- Hot Dog"]


class TestWeekPublication:
    def test_week_route_uses_one_session_and_returns_per_date_counts(self, app_module, client, skylight, kid_ids):
        pick(client, kid_ids["Parker"], ENTREES[0], "2026-08-24")
        pick(client, kid_ids["Kylee"], ENTREES[1], "2026-08-24")
        pick(client, kid_ids["Parker"], ENTREES[1], "2026-08-25")

        response = client.post("/api/send-week", json={"date": "2026-08-24"})

        assert response.status_code == 200
        data = response.json()
        assert data["ok"] is True
        assert data["sent"] == 3
        assert data["day_totals"] == {
            "2026-08-24": 2,
            "2026-08-25": 2,
            "2026-08-26": 2,
            "2026-08-27": 2,
            "2026-08-28": 2,
        }
        assert data["day_sent"] == {
            "2026-08-24": 2,
            "2026-08-25": 1,
            "2026-08-26": 0,
            "2026-08-27": 0,
            "2026-08-28": 0,
        }
        assert skylight.summaries() == ["K- Hot Dog", "P- Cheese Pizza", "P- Hot Dog"]
        assert app_module.skylight.opened == 1
        assert skylight.closed is True
