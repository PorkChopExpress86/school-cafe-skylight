# Monthly calendar

The calendar at `/calendar` shows one month of school days. Each day shows its menu availability, how many kids have a pick, a marker per kid, and the breakfast special. Choosing a day opens that week in the planner.

## Sub-features

- `cal-navigate` moves between months with the `Calendar month navigation` controls.
- `cal-availability` labels each day as available, menu unavailable, or non-school, based on the Menu Catalog.
- `cal-markers` shows `"<Kid>: <status>"` markers that reflect each kid's selection state.
- `cal-open-week` opens the planner week from a day link.

## How to get to it (user POV)

- Choose the `Calendar` link in the planner header.
- Open `/calendar?month=YYYY-MM`.

## Driving it with Playwright MCP

Preconditions:

- Doctor passes. **Sync now** was run on `/admin`, so the catalog covers the month.
- At least one selection exists in the month. Use the week-planner recipe or `POST /api/select`.

- **Open month.** `browser_navigate` to `http://127.0.0.1:8015/calendar?month=<YYYY-MM>`. The region `Monthly lunch calendar` is present.
- **Availability.** `browser_snapshot` the region. Synced school days show the available label, and weekends show the non-school label.
- **Markers.** `browser_find` regex `/<Kid>: /`. The day with the selection has a marker whose status is not empty.
- **Open week.** Click `"Open week of <date>"`. The URL becomes `/?date=<date>`, and the planner shows that week.
- **Proof.** Take screenshots of the month and the opened week. Run `verify.sh snapshot "$dir" <date>`, and check `availability` and `day_totals` in `api-month.json`.

## Gotchas

- On a fresh launch with no sync, every day reads as menu unavailable. Sync first, or the availability check proves nothing.
- Days from adjacent months have accessible names that end in `(adjacent month)`. Do not count them as days of the current month.
- On a narrow viewport the calendar renders as an agenda list. The day links keep the same accessible names.
