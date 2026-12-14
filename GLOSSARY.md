# School Lunch Planning

This context describes how a family chooses school lunches and publishes those choices to its Skylight meal plan.

## Language

**Kid**:
A child whose school-lunch choice is managed by the planner.

**Selection**:
A Kid's chosen lunch outcome for one school date: a Menu entree or Make at Home.
_Avoid_: Pick, meal record

**Selection Change**:
The replacement of one Kid's Selection for one school date. A Selection Change
supersedes any previous Published Selection for that Kid and date.
_Avoid_: Selection update, choice save

**Published Selection**:
A Selection whose Owned Skylight Sitting is confirmed to exist. A removed sitting or failed creation leaves the Selection unpublished.
_Avoid_: Sent Selection

**Selection Publication State**:
The planner-visible condition of a Selection after Meal-plan Publication:
Pending, Published with an Owned Skylight Sitting, or Make at Home included
without an Owned Skylight Sitting.
_Avoid_: Sent flag, sitting status

**Planner Readback**:
The current, Display Text-resolved planner state for requested dates: stored
Selections, per-date totals and published counts, and recent activity history.
_Avoid_: Route response, refreshed page

**Week Planner Readback**:
The current weekly planning view: the displayed Menu, Kids, Planner Readback,
and the current availability of school-menu and Skylight configuration.
_Avoid_: Week payload, dashboard data

**Month Planner Readback**:
The current read-only monthly planning view: calendar dates, each Kid's Selection
state summarized without entree names, and known School Menu availability. A
Selection remains visible when menu availability is unknown. Choosing a date opens its Week
Planner Readback.
_Avoid_: Month payload, calendar data, monthly dashboard

**Monthly Selection Summary**:
The compact per-Kid Selection and day-completion information shown for a date in
a Month Planner Readback. Make at Home is a completed Selection; publication is
a separate status.
_Avoid_: Calendar badge, lunch icon, daily progress

**School Menu Availability**:
The planner's known status of whether a date has School Menu lunch choices.
Weekends are non-school; a weekday without known lunch choices is menu
unavailable, not necessarily a school holiday.
_Avoid_: Holiday status, no-school status

**School Date**:
A calendar date interpreted in the school's America/Chicago time zone, whatever
zone the planner itself runs in.
_Avoid_: Browser date, device date, server date

**School Clock**:
The planner's one source of the current School Date and of the time it records
for activity, refreshes, and publications, all reckoned in America/Chicago.
_Avoid_: Server time, local time, now

**Menu Catalog Freshness**:
The most recent successful Menu Catalog Refresh time shown with a Month Planner
Readback to qualify the current availability information.
_Avoid_: Calendar sync time, menu date

**Week Menu**:
The School Menu Source choices presented for one planning week after Display Text is resolved.
_Avoid_: Menu response, fetched week

**School Menu Source**:
The school-published lunch choices from which the planner obtains its Week Menu and Menu Catalog items.
_Avoid_: Remote menu, fetched menu

**Menu Catalog**:
The source-unique set of Menu items, their Display Text, and the recent
history of Menu refresh attempts used to administer the planner.
_Avoid_: Admin response, cache table

**Menu Catalog Refresh**:
One attempt to retrieve upcoming School Menu Source choices and record them in the Menu Catalog.
_Avoid_: Menu sync, background job

**Planner Interaction State**:
The current local planning interaction: an in-progress Selection Change or
Meal-plan Publication and its retained outcome for the displayed week.
_Avoid_: Page state, hook state

**Publication Outcome**:
The typed Status and Phase vocabulary produced by Meal-plan Publication and
projected once into the stable planner response vocabulary.
_Avoid_: Send result string, response normalization

**Skylight Connection**:
The family's Skylight account and frame that the planner publishes to. It is
configured only when the email, password, and frame are all known; otherwise every
Meal-plan Publication and Breakfast Publication is skipped as not configured.
_Avoid_: Skylight config, Skylight login, Skylight client

**Owned Skylight Lunch Sitting**:
A Skylight Lunch entry managed by this planner for a Kid and date. Other family meal-plan entries are not owned by the planner.
_Avoid_: Existing sitting, calendar item, lunch entry

**Owned Skylight Breakfast Sitting**:
A Skylight Breakfast entry managed by this planner for a school date representing the school's breakfast offerings.
_Avoid_: Kid breakfast, morning entry

**Meal**:
The school service, Lunch or Breakfast, that a Week Menu, Breakfast Menu, or Owned Skylight Sitting belongs to.
_Avoid_: Meal type, serving line

**Breakfast Menu**:
The School Menu Source breakfast choices for a School Date.
_Avoid_: Morning menu, breakfast list

**Breakfast Special**:
The one Display Text-resolved hot entree featured from a School Date's Breakfast
Menu after daily staples are excluded, or a fixed fallback when only staples are
served. A School Date has a Breakfast Special, no breakfast (a weekend or a
weekday with no Breakfast Menu), or an unknown special when the School Menu
Source could not be read. Every planner view and Breakfast Publication reads
it through one rule.
_Avoid_: Featured breakfast, hot item, daily breakfast

**Breakfast Publication**:
The one-way replacement of Owned Skylight Breakfast Sittings for requested dates from cleaned School Menu Source breakfast choices.
_Avoid_: Breakfast sync, morning upload

**Breakfast Publication Summary**:
The per-status count of dates (published, updated, removed, skipped, failed)
and the first failed date's error (or, without one, the first skip reason) from
one Breakfast Publication, reported alongside a Menu Catalog Refresh or a Meal-plan Publication without changing their own result.
_Avoid_: Breakfast status, breakfast log

**Display Text**:
The text a human sees for a stored menu description: an active Display Override on the raw text, else the cased text, else an Override on the cased text. One rule, resolved in one place, so the entree a Kid picked and the Skylight recipe summary written for it cannot disagree.
_Avoid_: Formatted name, pretty text, title case

**Display Override**:
A permanent replacement a parent pins for one menu description. Stored under both the raw and the cased form of the description, so either spelling resolves.
_Avoid_: Alias, rename

**Meal-plan Publication**:
The one-way replacement of Owned Skylight Sittings for requested dates from a frozen snapshot of current Selections. Local Selections are authoritative, and each date is isolated from failures on other dates.
_Avoid_: Synchronization, send
