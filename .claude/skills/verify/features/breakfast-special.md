# Breakfast special

Each school day shows one featured breakfast. It is the first hot breakfast entree, skipping daily staples such as cereal and the breakfast bar. A day with only staples shows `Assorted Cereal & Yogurt`.

## Sub-features

- `bfast-week` shows a `Breakfast Special` band under each day on the week page.
- `bfast-calendar` shows a 🍳 chip with the special on calendar days.
- `bfast-fallback` shows `Assorted Cereal & Yogurt` when only staples are served.

## How to get to it (user POV)

- Open `/` or `/?date=YYYY-MM-DD` and read the band under each day header.
- Open `/calendar?month=YYYY-MM` and read the chip on each day.

## Driving it with Playwright MCP

Preconditions:

- Doctor passes. For `bfast-calendar`, **Sync now** was run on `/admin`.

- **Week band.** `browser_navigate` to `/?date=<monday>`, then `browser_find` text `Breakfast Special`. Each published school day has a band with a dish name that is not a staple.
- **Calendar chip.** `browser_navigate` to `/calendar?month=<YYYY-MM>`, then `browser_find` regex `/Breakfast: /` (the chip's title). Synced school days show the same dish as the week band.
- **Proof.** Take a screenshot of each view. Run `verify.sh snapshot "$dir" <monday>`. Confirm that `week[].breakfast` in `api-week.json` and `breakfast_specials` in `api-month.json` agree for the same date.

## Gotchas

- The week page fetches breakfast live when the catalog lacks it, but the calendar reads only the catalog. Before a sync, the calendar shows no chips, which is expected.
- Weekend days always have a `null` special.
- Display-name overrides from `/admin` also apply to the breakfast special.
