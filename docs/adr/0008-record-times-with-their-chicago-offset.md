---
status: accepted
---

# Record times with their Chicago offset

Every time the planner stores (activity history, publication, refresh attempts, catalog fetches and Display Override changes) comes from the School Clock. It is written as ISO-8601 in America/Chicago, with its UTC offset (`2026-12-12T21:00:00-06:00`). Before this decision, naive host time was mixed with naive Chicago time, and the container runs in UTC. As a result, a manual sync after 18:00 Central was logged under the next day's date and suppressed that day's scheduled refresh.

**Considered options:** UTC with `Z` was rejected because "already attempted today" compares against the School Date prefix of the stored string, so the stored date must be the School Date. Naive Chicago time was rejected because browsers parse it as browser-local time. Setting `TZ` in the container was rejected because it would hide naive clock reads instead of removing them. Ruff's `DTZ` rules keep naive reads out.

**Consequences:** existing naive rows are not backfilled, because nothing records which zone each was written in. String order of stored times is chronological except within the repeated hour when daylight saving time ends.
