# Post Elementary SchoolCafe to Skylight Lunch Planner

A single-family FastAPI and React application for choosing school lunches and
publishing those choices to a Skylight meal plan. It runs locally through
Docker Compose and stores its SQLite database on the host.

## Features

- Week Planner Readback for menu choices, Kids, and saved Selections.
- Month Planner Readback for a local, availability-qualified monthly summary.
- Menu Catalog administration, refresh history, and Display Overrides.
- Meal-plan Publication that replaces only this planner's owned Lunch sittings.

## Architecture

The application is a feature-oriented modular monolith. ADR-0004 is the
governing organization decision; `GLOSSARY.md` defines the domain vocabulary.

```
backend/lunch_planner/
  application.py              FastAPI composition, middleware, SPA serving
  application_lifespan.py     SQLite startup and scheduled refresh lifecycle
  main.py                     production entry point
  planner/                    Planner readback, Selection Changes, persistence, routes
  publication/                Meal-plan Publication, Skylight adapter, persistence, routes
  menu_catalog/               catalog readback, refresh, Display Text, persistence, routes
  school_menu/                SchoolCafe source and cached Week Menu
  persistence/                shared SQLite connection and schema lifecycle

frontend/src/
  app/                        application shell, routes, query client
  features/planner/           Week and Month Planner UI and API hooks
  features/menu-catalog/      catalog administration UI and API hooks
  shared/api/                 generic HTTP request helper
```

Feature routers own HTTP behavior. Feature persistence owns feature SQL.
`persistence/` owns only shared SQLite connection configuration and additive
schema lifecycle.

## Run with Docker Compose

1. Copy `.env.example` to `.env` and configure the SchoolCafe and Skylight
   values.
2. Build and start the production-shaped service:

   ```powershell
   docker compose up --detach --build
   docker compose ps
   Invoke-RestMethod http://127.0.0.1:8000/api/health
   ```

The unauthenticated service is bound to loopback only. Compose sets
`DATABASE_PATH=/data/app.db` and bind-mounts `data/`, so the host database is
`data/app.db`. See [backend/CONTAINER.md](backend/CONTAINER.md) for logs,
updates, backup, restore, and Linux UID/GID guidance.

## Development and verification

The backend suite is offline. Use the following maintained commands from the
repository root:

```powershell
cd backend; python -m pytest tests/ -q
cd backend; ruff check .
cd backend; mypy lunch_planner tools

cd frontend; npm.cmd test
cd frontend; npm.cmd run lint
cd frontend; npm.cmd run build
```

The frontend build copies its generated SPA into `backend/static/`; generated
assets remain untracked.

After Compose is healthy, these read-only smoke checks verify the key
production endpoints without modifying family data:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
Invoke-RestMethod http://127.0.0.1:8000/api/week
Invoke-RestMethod http://127.0.0.1:8000/api/admin
```

`python backend/tests/smoke_test.py` is a manual live-data tool, not part of
the offline pytest suite. Do not run a mutating smoke test against active family
data unless it records and restores the original selections.

## Further documentation

- [GLOSSARY.md](GLOSSARY.md) - domain vocabulary.
- [ADR-0004](docs/adr/0004-organize-code-by-domain-feature.md) - feature-oriented modular monolith decision.
- [backend/AGENTS.md](backend/AGENTS.md) - concise backend contributor guidance.
- [backend/DB_SCHEMA.md](backend/DB_SCHEMA.md) - SQLite schema and ownership.
