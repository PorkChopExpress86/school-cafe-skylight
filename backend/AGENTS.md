# Backend contributor guide

## Architecture

`lunch_planner` is a feature-oriented modular monolith. `application.py`
composes feature routers, shared middleware, lifecycle, and static SPA serving;
`main.py` is the production entry point. `composition.py` builds the
production external collaborators once, for `main.py` and the command-line
refresh: the Skylight Connection, the School Clock, the one School Menu Source
with the Week Menu and Breakfast Special built over it, and the standard Menu
Catalog Refresh.
`create_app` requires each one and has no production defaults (ADR 0007). Keep
routes thin and put behavior in the owning feature.

| Area | Owns |
|---|---|
| `planner/` | Planner Readbacks, Selection Changes, planner persistence, `/api/week`, `/api/month`, `/api/select` |
| `publication/` | Meal-plan Publication, typed outcome projection, Skylight adapter, publication persistence, send routes |
| `menu_catalog/` | catalog readback, refresh scheduling, Display Text and Overrides, catalog persistence, `/api/admin` routes |
| `school_menu/` | SchoolCafe source adapters, menu models, cached Week Menu |
| `persistence/` | SQLite connection configuration and additive schema lifecycle only |

The backend tests mirror these boundaries under `tests/planner/`,
`tests/publication/`, `tests/menu_catalog/`, `tests/school_menu/`, and
`tests/routes/`. Keep shared fixtures limited to cross-feature setup and fakes.

## Invariants

- Local Selections are authoritative. Meal-plan Publication owns replacement of
  only Stored-ID or exact-Kid-prefix Skylight sittings; never claim ownership by
  loose Kid-name matching.
- `MenuItemDisplayRead` is the single Display Text read seam. The admin-only
  bulk casing workflow lives in `menu_catalog/casing.py`; read and ingest paths
  do not invoke a model.
- `MenuCatalogRefresh` is the single automated refresh policy. The FastAPI
  lifecycle polls it; do not add a cron or systemd scheduler.
- Routes expose only published Skylight configuration. Credentials stay inside
  `publication/skylight_adapter.py`, behind the Skylight Connection.
- Tests build the app through `create_app` with in-memory collaborators. An
  autouse tripwire fails any test that reaches the real Skylight login or the
  SchoolCafé HTTP request. Seed the in-memory School Menu Source by Meal
  instead of patching the Week Menu or Breakfast Special.
- Take "today" and "now" from the School Clock (`school_clock.py`); tests pass
  a `FixedSchoolClock`. Every stored time is ISO-8601 in America/Chicago with its
  offset, handed to the persistence function by the owning workflow (ADR 0008).
  Ruff's `DTZ` rules keep naive `datetime.now()` and `date.today()` out.
- Register static SPA serving after API routes.

## Commands

```bash
cd backend; python -m pytest tests/ -q
cd backend; ruff check .
cd backend; mypy lunch_planner tools
cd frontend; npm test
cd frontend; npm run build
docker compose up --detach --build
docker compose ps
```

Run backend scripts that import `lunch_planner` as modules from `backend/`, for
example `python -m tools.skylight_inspect`.

Compose stores SQLite at `data/app.db`; stop `app` before copying or restoring
that database. `python backend/tests/smoke_test.py` is manual live-data verification,
not an offline test.

See `GLOSSARY.md` for domain terms, `docs/adr/` for accepted decisions, and
`DB_SCHEMA.md` for table and persistence ownership.
