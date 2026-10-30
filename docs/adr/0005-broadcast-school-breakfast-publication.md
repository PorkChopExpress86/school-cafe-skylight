---
status: accepted
---

# Broadcast School Breakfast Publication

School breakfast will be modeled as an informational, school-wide broadcast rather than a per-Kid Selection. Unlike lunch, where each Kid chooses a specific entree or Make at Home, breakfast in the school district offers standard daily staples (cereal bowls, breakfast bars, yogurt) alongside one rotating hot special (e.g. French Toast Sticks, Breakfast Tacos, Waffles).

The planner retrieves the school breakfast menu from SchoolCafé (`ServingLine: Breakfast - ELE`, `MealType: Breakfast`), filters to `BREAKFAST ENTREE`, cleans packaging and portion noise with regex normalizers, resolves Display Text through the existing override system, and isolates the daily featured special by excluding configured daily staples.

On Skylight, the breakfast sitting is published directly to the "Breakfast" meal category with the cleaned featured special as the recipe title and an `[School Breakfast]` marker in the sitting notes. The marker establishes planner ownership so subsequent publications update the school breakfast entry without mutating or removing family home breakfast entries. Breakfast publication runs automatically during Menu Catalog Refreshes and is re-asserted whenever a user publishes lunch selections.
