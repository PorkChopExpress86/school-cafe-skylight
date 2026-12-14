---
status: accepted
---

# Compose external dependencies once

The planner's external dependencies are the Skylight Connection, the School Menu Source, and the School Clock. Each is built once, in one production composition module, which both the application entry point and the command-line refresh use. The other collaborators built from them (the Week Menu, the Breakfast Special, the two Breakfast Publications and the standard Menu Catalog Refresh) are created there too. They are handed to `create_app` as required arguments with no production defaults. Feature modules never reach a module-level production instance.

Before this decision, module-level singletons and default arguments let every caller reach a production adapter on its own. The supposedly offline test suite logged in to the family's real Skylight account. A Menu Catalog Refresh bypassed its injected School Menu Source and read SchoolCafé a second time. And "is Skylight configured" was decided three different ways. Required arguments make the in-memory adapters the only thing a test can build an app from, so offline tests are offline by construction. An autouse tripwire on the pyskylight login and the SchoolCafé HTTP request turns any future leak into a test failure. ADR 0006's single attachment point is unchanged: the standard Menu Catalog Refresh factory still attaches Breakfast Publication, but it now receives its collaborators instead of reaching for them.

The Breakfast Publication attached to a refresh reads the Menu Catalog only, because the refresh has just stored everything the School Menu Source returned for those dates. The Breakfast Publication that Meal-plan Publication receives still falls back to the live Breakfast Menu. Both read the same Breakfast Special.
