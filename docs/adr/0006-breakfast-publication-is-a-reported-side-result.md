---
status: accepted
---

# Breakfast Publication is a reported side result

Breakfast Publication runs after every Menu Catalog Refresh and after every Meal-plan Publication, as ADR 0005 requires. Its failures do not change the result of either one: a refresh whose menus were stored stays refreshed, and lunch publication keeps `ok` tied to the Kids' Selections. Instead, each run returns a Breakfast Publication Summary. The refresh stores that summary in Refresh History, reports it on a manual sync, and passes a scheduled breakfast failure to the failure reporter. Meal-plan Publication returns it as a separate `breakfast` result, which the planner shows only when breakfast failed.

The standard Menu Catalog Refresh factory is the single place Breakfast Publication is attached, through a typed seam whose `publish(dates)` returns outcomes. That way the scheduled refresh, the admin sync, the CLI and the default application composition cannot diverge again. Meal-plan Publication receives a Breakfast Publication rather than constructing one, and shares its Skylight session with it. The two stay separate modules because they recognize owned sittings by different rules: the `[School Breakfast]` note marker versus Stored IDs and exact Kid prefixes (ADR 0001).

Failing the refresh would hide that the Menu Catalog is current behind a Skylight problem. Failing lunch would misstate which Selections were published.
