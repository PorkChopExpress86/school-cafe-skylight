# Week planner

The week planner at `/` shows each school day's lunch entrees for one week. A parent picks one entree or **Make at home** per kid per day, and the choice persists and appears in the activity history.

## Sub-features

- `week-browse` moves between weeks with `← Prev`, `This week`, and `Next →`.
- `week-select` picks an entree for a kid. Picking another entree for the same kid and day replaces the first one.
- `week-make-home` picks **Make at home** instead of a school entree.
- `week-history` logs each selection in `Selection & Activity History`.

## How to get to it (user POV)

- Open `/`, which shows the current week.
- Open `/?date=YYYY-MM-DD` for the week that contains that date.
- Choose a day link `Open week of YYYY-MM-DD` on `/calendar`.

## Driving it with Playwright MCP

Preconditions:

- Doctor passes. `monday=$(.claude/skills/verify/scripts/verify.sh pick-week)` returns a date.
- The first kid has no selection on the chosen Monday.

- **Open week.** `browser_navigate` to `http://127.0.0.1:8015/?date=<monday>`. The banner reads `Week of <Mon DD, YYYY>`.
- **Select entree.** `browser_find` with regex `/<Kid> will eat/`, then `browser_click` the first match's ref. That button's text changes from `·` to `✓`.
- **Replace selection.** Click `"<Kid> will eat <other entree>"` on the same day. The new button shows `✓` and the first button returns to `·`.
- **Make at home.** Click `"<Kid> will make at home"` on the same day. It shows `✓`, and no entree button for that kid and day does.
- **History.** `browser_find` text `Selected`. The history panel lists the kid, the date, and the selection.
- **Proof.** Take a screenshot into the evidence dir. Run `verify.sh snapshot "$dir" <monday>`. In `api-week.json`, `selections[<date>][<kid_id>].selection` holds the value you picked. In `db.json`, `selections` has the same row and `selection_history` logs it.

## Gotchas

- On a fresh launch the week menu is fetched live from SchoolCafé. If the page shows `Could not fetch menu: HTTPError ...`, check `SCHOOL_ID` in the container first. A quoted value in `.env` once caused HTTP 400. The helper now strips the quotes.
- Weeks that SchoolCafé has not published show no entrees. That is missing source data, not a planner bug. Late December 2026 is one example. Use `pick-week` instead of guessing a date.
- A selection already sent to Skylight is locked, and clicking it does nothing. This instance cannot reach that state because Skylight is disabled.
- On a narrow viewport each selection button sits inside a chip that shows the kid's name. The accessible names do not change.
