---
name: verify
description: Launch an isolated copy of the School Lunch Planner (FastAPI JSON API + React SPA, built from the current checkout) and drive it in a browser with the Playwright MCP tools or with curl to prove a change works. Use after changing planner, calendar, menu catalog, breakfast, or Skylight publication behavior, or whenever you need evidence from the real app instead of unit tests.
---

# Verify the School Lunch Planner

The app is one container: FastAPI serves `/api/*` and the built React SPA at `/`, `/calendar`, and `/admin`. The user's production instance is the Compose service `app` on port `8005`, with real data in `data/app.db` and real Skylight credentials. **Never drive, restart, or rebuild that instance for verification.** Verify against the isolated instance this skill launches.

The helper is `.claude/skills/verify/scripts/verify.sh`. Run it from anywhere in the repo:

```bash
.claude/skills/verify/scripts/verify.sh launch            # build + start, wait until usable
.claude/skills/verify/scripts/verify.sh doctor            # is this instance safe and worth driving?
.claude/skills/verify/scripts/verify.sh pick-week [date]  # first Monday from date with published entrees
.claude/skills/verify/scripts/verify.sh evidence <name>   # print a fresh evidence dir
.claude/skills/verify/scripts/verify.sh snapshot <dir> <date>  # save API + DB state for date into dir
.claude/skills/verify/scripts/verify.sh cleanup           # remove container + scratch DB, keep evidence
```

## Launch

`verify.sh launch` does the following:

1. Builds the current working tree with `backend/Containerfile` as `school-cafe-skylight:verify`. This includes `npm run build` of the SPA. The production `:latest` tag is never touched. The image carries a label `scs-verify.source` with a hash of the build inputs on disk. A rebuild after a code change takes about 1 to 2 minutes, and a cached build takes seconds.
2. Starts the container `scs-verify` with the label `scs-verify=1` on `http://127.0.0.1:8015`. Set `VERIFY_PORT` to use another port.
3. Mounts an empty scratch data dir, `~/.cache/school-cafe-verify/data`, at `/data`. The app creates the schema and seeds the default kids on first start.
4. Passes only the `SCHOOL_*` settings from `.env`, with surrounding quotes stripped, and forces `SKYLIGHT_EMAIL`, `SKYLIGHT_PASSWORD`, and `SKYLIGHT_FRAME_ID` empty.

The instance is ready when `/api/health` returns `{"status":"ok"}` and `/api/week` returns a `kids` array. The script waits up to 30 seconds for both and prints `ready: http://127.0.0.1:8015`. Launch refuses to start when `scs-verify` already exists or the port is taken.

The week menu comes live from SchoolCafé, which is read-only. The calendar and admin pages read the local Menu Catalog, which is empty until you press **Sync now** on `/admin` or `POST /api/admin/sync`.

## Doctor

Run `verify.sh doctor` before the first drive, after anything surprising, and after any failed drive. It checks the following, all read-only:

- The container is running.
- The container carries the `scs-verify` label, so this run started it.
- The container runs the current `:verify` image.
- The image was built from the code on disk. The helper compares the image's `scs-verify.source` label with a fresh hash of every tracked and untracked, non-ignored file under `backend/Containerfile`, `backend/requirements.txt`, `backend/lunch_planner/`, `backend/tools/`, and `frontend/`.
- The Skylight credentials are empty inside the container.
- `DATABASE_PATH` is the scratch `/data/app.db`.
- `/api/health` answers, and `/api/week` returns the seeded kids.

Drive only when it prints `doctor: instance is safe to drive`. When the build-input check fails, you changed code after the last launch. Run `cleanup`, then `launch`. Never report a proof from an instance that failed this check.

## Drive

**Browser.** Use the Playwright MCP tools (`mcp__plugin_playwright_playwright__browser_navigate`, `browser_find`, `browser_snapshot`, `browser_click`, `browser_type`, `browser_take_screenshot`). Find elements by accessible name with `browser_find`, then click the returned `ref`. Stable handles:

- Selection buttons: `"<Kid> will eat <Entree>"` and `"<Kid> will make at home"`. A locked button adds `(published to Skylight)` or `(included as Make at Home)`.
- Week page: the `"Week navigation"` nav holds `← Prev`, `This week`, and `Next →`. The buttons `Send to Skylight` (per day) and `Send Week to Skylight` publish. `?date=YYYY-MM-DD` opens a given week.
- Calendar: `/calendar?month=YYYY-MM` opens a month. Also `"Monthly lunch calendar"`, `"Calendar month navigation"`, day links `"Open week of YYYY-MM-DD"`, and kid markers `"<Kid>: <status>"`.
- Admin: `Sync now`, the `Search items...` textbox, a `Display name` textbox with `Save` per item, and `Last Sync Status`.

Kid names come from the seeded defaults. Read them from `/api/week` (`kids[].name`) instead of hard-coding them.

Pick dates with `monday=$(.claude/skills/verify/scripts/verify.sh pick-week)`. It returns the first Monday, from today or from a given date, whose week has published SchoolCafé entrees. On Saturday or Sunday it starts from the coming Monday. It fails with `no published SchoolCafe week in the 8 weeks from <date>` instead of handing you an empty week.

**API.** Use `curl -s` against `http://127.0.0.1:8015`:

| Route | Use |
|---|---|
| `GET /api/week?date=YYYY-MM-DD` | week menu, kids, selections, breakfast per day |
| `GET /api/month?month=YYYY-MM` | calendar readback, availability, `breakfast_specials` |
| `POST /api/select` `{"kid_id":1,"menu_date":"...","selection":"..."}` | set a selection (`__MAKE_AT_HOME__` for make at home) |
| `POST /api/send-day` `{"menu_date":"..."}`, `POST /api/send-week` `{"date":"..."}` | Meal-plan Publication |
| `GET /api/admin`, `POST /api/admin/sync`, `POST /api/admin/override` `{"original":"...","replacement":"..."}` | Menu Catalog |

**Database (read-only second view).** `verify.sh snapshot` dumps the tables a proof needs. For an ad hoc query, run `docker exec scs-verify python -c "import sqlite3; c=sqlite3.connect('/data/app.db'); print(c.execute('<query>').fetchall())"`. Tables: `kids`, `selections`, `selection_history`, `menu_items`, `menu_sync_log`, `menu_item_overrides`.

Feature recipes live in [`features/README.md`](features/README.md).

## Evidence

Run `dir=$(.claude/skills/verify/scripts/verify.sh evidence <feature-id>)`. It creates `.verify-evidence/<timestamp>-<feature-id>/` in the repo, which is gitignored. Save screenshots there with `browser_take_screenshot` and an absolute `filename`. The Playwright MCP server writes only inside the repo, so do not point it at `/tmp` or `~/.cache`.

After the action, run `.claude/skills/verify/scripts/verify.sh snapshot "$dir" <YYYY-MM-DD>`. It saves the following files:

- `api-week.json` holds `GET /api/week?date=<date>`.
- `api-month.json` holds `GET /api/month?month=<YYYY-MM>`.
- `db.json` holds `kids`, `selections`, `selection_history`, `menu_item_overrides`, and the last 5 rows of `menu_sync_log`.

Proof standards:

- Drive the real user path: the SPA button or the public `/api` route. Never write to SQLite to set up a result you then claim.
- Capture the action and the resulting state. One example is the accessible name changing from `·` to `✓` plus the screenshot.
- Verify the side effect with a second view. `verify.sh snapshot` saves the API and database views next to the screenshot.
- Skylight is the only external system with writes. It is isolated by empty credentials, not by mocks, so a successful publication cannot be proven here. See [`features/skylight-publication.md`](features/skylight-publication.md).

## Cleanup

Run `verify.sh cleanup`. It removes only a container named `scs-verify` that carries the `scs-verify=1` label, and refuses otherwise. It also deletes the scratch data dir. It never touches the production `app` service, `data/app.db`, or `.verify-evidence/`. Then call `browser_close`. Run cleanup after every failed iteration too, so a broken run does not hold port 8015.

After cleanup, `ls .verify-evidence/` must still list this run's directory.
