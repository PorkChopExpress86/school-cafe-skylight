# Skylight publication

`Send to Skylight` on a day and `Send Week to Skylight` in the header publish each kid's lunch picks, and the school breakfast special, as meal sittings on the family's Skylight calendar.

## Sub-features

- `pub-day` sends one day's selections.
- `pub-week` sends the whole week.
- `pub-not-configured` refuses with a message when Skylight is not configured.
- `pub-success` creates or replaces the owned Skylight sittings and locks the sent selections.

## How to get to it (user POV)

- Choose `Send to Skylight` in a day's header on `/`. It is enabled once the day has a selection.
- Choose `Send Week to Skylight` in the planner header.

## Driving it with Playwright MCP

Preconditions:

- Doctor passes, including `Skylight credentials are empty inside the container`.
- The chosen day has at least one selection.

- **Send day.** Click the day's `Send to Skylight`. A notification shows `Skylight is not configured: set SKYLIGHT_EMAIL, SKYLIGHT_PASSWORD and SKYLIGHT_FRAME_ID in .env.`, and the day's counter stays `0/<n> sent`.
- **Send week.** Click `Send Week to Skylight`. The page shows the same refusal, and no selection becomes locked.
- **API check.** `POST /api/send-day {"menu_date":"<date>"}` returns `"ok": false` with that message. `docker logs scs-verify` shows no outbound Skylight errors.
- **Proof.** Take a screenshot of the notification. Save the send response JSON to the evidence dir. Run `verify.sh snapshot "$dir" <date>`. In `db.json`, every `selections` row has `sent_at` set to `null`.

## Gotchas

- `pub-success` is verified-unreachable by design. It needs real Skylight credentials, and it writes to the family's live calendar. Do not add credentials to the verification instance to reach it. The offline pytest suite covers it with a fake client. Report it as unreachable, with the prerequisite "real Skylight account writes".
- Never verify publication against the production service on port `8005`. Its sends are real.
