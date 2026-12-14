"""The planner answers only its own pages: no cross-site writes, no rebinding.

The planner has no sign-in, so a page on another site, open in a browser that
can reach it, must not be able to change Selections or trigger Publication or
catalog refreshes. These tests act as that hostile page.
"""

from __future__ import annotations

from conftest import ENTREES, MENU_DATE

EVIL_ORIGIN = "http://evil.example.org"
VITE_DEV_ORIGIN = "http://localhost:5173"


def _select(client, kid_id, headers):
    return client.post(
        "/api/select",
        json={"kid_id": kid_id, "menu_date": MENU_DATE, "selection": ENTREES[0]},
        headers=headers,
    )


def _selections(client):
    return client.get(f"/api/week?date={MENU_DATE}").json()["selections"]


def test_a_cross_site_write_is_refused(client, kid_ids) -> None:
    response = _select(client, kid_ids["Parker"], {"Origin": EVIL_ORIGIN})

    assert response.status_code == 403
    assert _selections(client) == {}


def test_a_cross_site_referer_without_origin_is_refused(client, kid_ids) -> None:
    response = _select(client, kid_ids["Parker"], {"Referer": f"{EVIL_ORIGIN}/page"})

    assert response.status_code == 403
    assert _selections(client) == {}


def test_a_same_origin_write_is_served(client, kid_ids) -> None:
    own_origin = str(client.base_url).rstrip("/")

    response = _select(client, kid_ids["Parker"], {"Origin": own_origin})

    assert response.status_code == 200


def test_a_write_through_the_vite_dev_proxy_is_served(client, kid_ids) -> None:
    """The dev proxy rewrites Host to the backend, so the page's Origin differs."""
    response = _select(client, kid_ids["Parker"], {"Origin": VITE_DEV_ORIGIN})

    assert response.status_code == 200


def test_a_write_without_browser_headers_is_served(client, kid_ids) -> None:
    """Scripts and the smoke test send no Origin or Referer."""
    assert _select(client, kid_ids["Parker"], {}).status_code == 200


def test_a_rebound_host_name_is_refused(client, kid_ids) -> None:
    """DNS rebinding: the hostile page's own name now points here, so its Origin
    matches Host and only the Host allow-list can tell the request apart."""
    rebound = {"Host": "rebind.evil.example"}

    read = client.get("/api/health", headers=rebound)
    write = _select(client, kid_ids["Parker"], {**rebound, "Origin": "http://rebind.evil.example"})

    assert read.status_code == 400
    assert write.status_code == 400
