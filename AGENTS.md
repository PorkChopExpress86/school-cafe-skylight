# Repository Guidelines

## Project Structure & Module Organization

This is a FastAPI JSON API with a React/Vite single-page application. Backend code lives in the feature-oriented `backend/lunch_planner/` package: `planner/`, `publication/`, `menu_catalog/`, and `school_menu/`, with shared SQLite infrastructure under `persistence/`. Backend tests mirror those features under `backend/tests/`. The React app is organized into matching feature folders under `frontend/src/features/`; only generic HTTP plumbing belongs in `frontend/src/shared/`. Generated SQLite data and built assets are ignored.

Read `backend/AGENTS.md` before changing API, persistence, Skylight publication, or container behavior: it records the domain vocabulary and ownership/security invariants.

## Build, Test, and Development Commands

- `cd backend; python -m pytest tests/ -q` runs the offline Python suite.
- `cd backend; ruff check .` checks Python lint and import ordering.
- `cd backend; mypy lunch_planner tools` type-checks maintained backend modules.
- `cd frontend; npm run dev` starts the Vite development server; it proxies `/api` to the backend.
- `cd frontend; npm test` runs the offline Vitest behavior suite. `npm run lint` runs Oxlint. `npm run build` type-checks, builds the SPA, and copies it to `backend/static/`.
- `docker compose up --detach --build` builds and starts the production service. Verify it with `docker compose ps` and `/api/health`.

CI (`.github/workflows/ci.yml`) runs Ruff, mypy, pytest, Oxlint, Vitest and the SPA build on every pull request and push to `main`; run the same commands locally before pushing.

To check a change in the real app, use the `/verify` skill (isolated container on port 8015). Do not drive or rebuild the production service on port 8005.

Use `python backend/tests/smoke_test.py` only against a running local service; it is a manual live-data check, not a pytest test.

## Coding Style & Testing

Use four-space Python indentation, `from __future__ import annotations`, and Ruff's 120-character limit. Keep FastAPI routes thin and place I/O behind explicit adapters or workflows. Use `PascalCase` for Python classes and React components, `snake_case` for Python functions/modules, and `camelCase` for TypeScript values and hooks (for example, `useApi.ts`).

Add focused `test_*.py` coverage for behavior changes. The suite uses fixtures and fakes so it remains offline; do not introduce live SchoolCafé or Skylight calls into unit tests.

Stored times carry a Chicago offset (ADR 0008). Format them in the UI with `formatStoredTime` (`frontend/src/features/planner/storedTime.ts`), never `new Date(value).toLocaleString()` directly.

## Commits, Pull Requests, and Configuration

Recent history uses Conventional Commit-style subjects, e.g. `fix: preserve selections after smoke tests`; keep subjects imperative and scoped. Pull requests should state the behavioral change, tests run, related issue (if any), and include screenshots for UI changes.

Copy `.env.example` to `.env` for Compose configuration. Compose stores SQLite at the bind-mounted `data/app.db`; keep credentials, token caches, database files, and generated frontend assets untracked. Never return raw Skylight credentials from an API response.

## Agent skills

### Issue tracker

GitHub Issues are the issue tracker. See `docs/agents/issue-tracker.md`.

### Triage labels

Default canonical labels are used. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout: `GLOSSARY.md` and `docs/adr/`. See `docs/agents/domain.md`.

<!-- vault-memory:start -->
## Shared Project Memory

Project memory ID: `school-cafe`.

For substantial work, use the user-level `vault-memory` workflow when available. If this checkout is not mapped to the project ID above, ask once before registering it. At completion, record a concise handoff and update current state. If the workflow is unavailable, continue normally.
<!-- vault-memory:end -->
