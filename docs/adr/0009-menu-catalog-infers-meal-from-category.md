---
status: accepted
---

# The Menu Catalog infers the Meal from the category

The Menu Catalog keys items by School Date and description and does not store the Meal. A stored item's Meal is inferred from its SchoolCafé category: breakfast categories contain "BREAKFAST", and everything else is lunch.

Adding the Meal to the primary key would require rebuilding the table, which breaks the additive-only schema rule. It would only prevent one collision: an item served at both Meals on the same date, which overwrites the earlier Meal's row. On 2026-12-04 there had been no such collision in 460 stored items, and SchoolCafé had used only two categories.

Reconsider this if a description is served at both Meals on the same date, or if SchoolCafé introduces categories this rule misreads.
