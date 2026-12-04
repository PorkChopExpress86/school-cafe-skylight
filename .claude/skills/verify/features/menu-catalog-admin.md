# Menu catalog admin

The admin page at `/admin` lets a parent pull the next four school weeks from SchoolCafé on demand, see the last sync result, search cached items, and set a display name that replaces an item's text everywhere in the app.

## Sub-features

- `admin-sync` fetches four weeks of lunch and breakfast with **Sync now** and reports the item count.
- `admin-status` shows `Last Sync Status` from the refresh log.
- `admin-search` filters items by display name, raw description, or category, for example `breakfast`.
- `admin-override` saves a display name, and the planner shows it.
- `admin-ai-casing` is the `Auto-Case All (Gemini AI)` button.

## How to get to it (user POV)

- Choose `Menu sync admin →` in the planner footer.
- Open `/admin`.

## Driving it with Playwright MCP

Preconditions:

- Doctor passes. A fresh database shows `No menu items cached yet.`

- **Sync.** Click `Sync now`. The button reads `Syncing...` and then returns. `Last Sync Status` reports a success with an item count above 0.
- **Search.** Type `breakfast` into `Search items...`. Only rows tagged `Breakfast` remain.
- **Override.** On one lunch item, type a new name into `Display name` and click `Save`. The row shows `Overridden`. Open `/?date=<a week containing the item>`, and the planner shows the new name.
- **Proof.** Take screenshots of the status panel and the overridden row. Save `curl -s http://127.0.0.1:8015/api/admin` to the evidence dir. Run `verify.sh snapshot "$dir" <date>`, and check `menu_sync_log` and `menu_item_overrides` in `db.json`.

## Gotchas

- Sync calls SchoolCafé live and stores only what is published. A short horizon such as `2026-12-10` means SchoolCafé has nothing later, not that the sync failed.
- A sync on Saturday or Sunday covers the four weeks that start next Monday. On a weekday the four weeks include the current week.
- `admin-ai-casing` is verified-unreachable here. It shells out to an `agy` binary that the image does not ship. Without it the button finishes and leaves every display name unchanged, so a click proves nothing. Report it as unreachable, with the prerequisite "`agy` on PATH".
- A sync also triggers breakfast publication to Skylight. With empty credentials that step is skipped silently, and the sync still succeeds.
