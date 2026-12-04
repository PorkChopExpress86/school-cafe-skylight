# School Lunch Planner verification map

This directory is the maintained source for verifying what a parent sees and does in the School Lunch Planner. Read this index, then use the matching feature file as the recipe.

## Baseline preconditions

- Run `.claude/skills/verify/scripts/verify.sh launch`. The app is at `http://127.0.0.1:8015` with an empty scratch database and the default kids seeded.
- Require `verify.sh doctor` to print `doctor: instance is safe to drive`.
- Read kid names and IDs from `GET /api/week` (`kids[]`). Do not hard-code them.
- Never drive the production Compose service on port `8005`.

## Driving conventions

- Start every recipe from a fresh launch unless its preconditions say otherwise.
- Find elements by accessible name with the Playwright MCP `browser_find`, then click the returned `ref`.
- Pin dates with `?date=YYYY-MM-DD` and `?month=YYYY-MM`. Get a published school week with `monday=$(.claude/skills/verify/scripts/verify.sh pick-week)`.
- The calendar and admin pages read the local Menu Catalog. Press **Sync now** on `/admin` first when a recipe needs catalog data.

## Proof and skip reporting

- Save artifacts in the directory that `verify.sh evidence <feature-id>` prints.
- UI proof is a screenshot plus the accessible name or text that changed.
- Mutation proof adds a second view. Run `verify.sh snapshot <dir> <date>` after the action.
- Report an unreachable path with the attempted route and the unmet precondition. Do not report it as verified through a different path.

## Coverage status

- On 2026-11-29 the `week-select` and `week-history` steps of [Week planner](./week-planner.md), and the `pub-not-configured` API check, were driven live with evidence.
- The other recipes were written from source and have not been driven yet. Treat their exact labels and messages as unconfirmed until `/maintain-verification-skill` drives them.

## Features

- [Week planner](./week-planner.md) covers browsing weeks, picking an entree or make at home per kid, and the activity history.
- [Monthly calendar](./monthly-calendar.md) covers month navigation, availability states, kid markers, and opening a week.
- [Menu catalog admin](./menu-catalog-admin.md) covers manual sync, sync status, search, and display-name overrides.
- [Breakfast special](./breakfast-special.md) covers the featured breakfast shown on the week page and the calendar.
- [Skylight publication](./skylight-publication.md) covers the send buttons and the not-configured refusal this instance can prove.
