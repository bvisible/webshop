---
paths:
  - "webshop/webshop/utils/{used_items,test_used_items}.py"
  - "webshop/webshop/product_data_engine/{listing_context,query,filters,test_second_hand_toggle}.py"
  - "webshop/www/occasions/**"
  - "webshop/public/js/override/item.js"
  - "webshop/public/js/product_ui/views.js"
  - "webshop/patches/*{condition,used_units}*.py"
---
<!-- //// Neoffice — added file (no upstream equivalent): what a used unit is, when it counts as sold, and every surface that must read it. -->

The copy of the Item's fields to its Website Item lives in Commera since 2026-12-24 (`commera/webshop_catalog/item_sync.py`);
`crud_events/item/update_website_item.py` only names it.

### Second-hand units (occasion)

A used or refurbished unit is **its own Item**, linked to the new item through
`condition_of_item` — never a variant (a systematic attribute combination),
never a serial number (the cart adds items, and there is no price per serial).
The Item carries the condition (custom fields from
`patches/add_item_condition_fields.py`: `item_condition` New / Refurbished /
Second-hand, `condition_grade`, `condition_details`, `condition_of_item`;
the native `warranty_period` in days is what the page shows in months).
Website Item mirrors them (`fetch_from` + `crud_events/item/update_website_item.py`).

- Vocabulary lives in `webshop/utils/used_items.py`: what counts as second-hand,
  the schema.org / Google Merchant condition URL (the product page's JSON-LD
  used to write `NewCondition` for everything), warranty in months.
- `create_used_unit()` is the one-click action on the new item's form: copy,
  Item Price on the shop's list, Material Receipt, Website Item seeded from the
  new item's page.
- The value is `Second-hand`, not `Used`: `Used` is already translated
  "Utilisé" (coupons) in `fr.po`.
- **Two ways in, both verified on screen.** Either set the Item's `Condition`
  to Second-hand / Refurbished (the grade, story and "used unit of" fields
  appear, the Website Item mirrors on save, `/occasions` lists it at once), or
  press "Create Used Unit" on the new item, which does all of that plus the
  price, the stock receipt and the publication in one dialog.
- **The Condition section closes the Item's Details tab (`insert_after: uoms`),
  not `brand`.** A custom field lands right after its anchor, ahead of the
  older ones sharing it; a section break after `brand` therefore swallowed
  every other app's fields there (attachments, collection, alcohol flag).
  `move_item_condition_section` relocates it on existing sites.
- `/occasions` is `/all-products` with the Condition facet locked
  (`www/occasions`, `product_data_engine/listing_context.py`,
  `window.locked_field_filters`). In the sidebar the used units are a **toggle next to
  the discount one** (`views.js` `get_second_hand_filter_html`, 2026-09-13): the same
  life as "discounted only" — a checkbox, a preference kept for the visit in `sessionStorage`,
  a chip — and one query key, `second_hand`, that the engine resolves to
  `SECOND_HAND_CONDITIONS` in `build_fields_filters`, so both query paths agree. The
  link to `/occasions` that stood at the top of the sidebar is gone. Webshop Settings accepts a **Select** as a
  filter field for this; the facet only renders once a published item is not
  New. The badge is drawn once, in
  `templates/includes/product_card.html`.
- **The catalogue's toggles last for the visit** (2026-09-14). Discount, second-hand and stock
  live in `sessionStorage` through `webshop.filter_store` (top of `views.js`): in localStorage a
  toggle ticked once greeted every later visit with a filtered catalogue — on a shop with no
  discounted product, an empty grid. A toggle the page does not offer is never on
  (`window.discount_count` / `window.second_hand_count` at 0), and the discount toggle is not
  drawn when no product is discounted. "Clear all" shows only under a filter and clears the
  toggles too; the sidebar's "· N produits" is the listing's own figure (event
  `webshop:listing-count` from `update_active_filters_display`), only under a filter — it ran a
  query of its own that ignored the toggles and printed the whole catalogue's size at every load.
  An empty result clears the previous tiles.

- **Sold means gone** (2026-09-14). A used unit is one of a kind, so `Website Item.sold`
  (read-only, set on save and kept by the stock ledger: the `Stock Ledger Entry` `on_submit`
  hook in `utils/used_items.py` remembers the used units a voucher moves, and a `"*"`
  `on_submit`/`on_cancel` hook recomputes them once the voucher is done — ERPNext updates the
  warehouse's Bin only AFTER the ledger entry's submit, so a flag computed in that hook read the
  stock before the sale and the unit stayed listed; the CI caught it) takes it out of
  every listing path (`ProductQuery.filters` carries `["sold", "=", 0]` next to `published`,
  and the hand-written SQL paths say `wi.sold = 0`), out of the sidebar's second-hand count and
  out of the sitemap, and out of every other surface that offers products: the search (grid and
  legacy index), the quick order, the carousels, the product page's recommendations, "bought
  together", the discount queries, the facets' counts, the category cards and the brand counts.
  They had kept offering sold units, and their counts drifted by every unit the shop ever sold.
  `TestEveryOfferReadsSold` reads those modules for a query on `published` that forgets `sold`.
  A used unit shown without stock is one the shop cannot source, so the tile and the page print
  "Sold" only when `sold` says so, "Out of stock" otherwise. Its page answers a **302** to the new model (a bookmark, a search result:
  the unit is gone, the product is not), temporary because a return puts the unit back on sale
  at the same address. `patches/mark_sold_used_units` gave the units published before the field
  their value once. **What "sold" reads is the unit's own stock**: nothing available in any
  warehouse, orders' reservations deducted (`used_unit_in_stock`). The first version asked the
  shop's exposure rule (the multi-warehouse sources, or the website warehouse), and a unit on
  hand where the shop does not look (45 pieces and no website warehouse, on osiris) read as
  sold, left the catalogue and redirected its page; such a unit is out of stock on its page,
  which the merchant sees. A `Sales Order` `on_submit`/`on_cancel` hook recomputes the units an
  order holds, so a unit leaves the catalogue when it is ordered, not when it ships.
  `patches/recompute_sold_used_units` applies the rule once to existing sites. Never unpublish for this: frappe's renderer 404s an unpublished page
  before `get_context` can redirect, and the merchant would read "unpublished" as a mistake.
- **The new model and its used copies see each other.** The new item's page lists its
  in-stock used units right under the buy button (`get_used_units`; they sat after the offers,
  where nobody saw them); a used unit's page shows the new model as a card — picture, price on
  this site's list, stock, "See the new model" (`get_new_model`, on
  `condition_info.reference`) — and the other used copies of the same model
  (`get_sibling_units`). One Jinja macro, `used_unit_row`, draws every row; a price shows only
  where the page shows its own (`price_info`, empty for a visitor on a shop that hides prices).
- **A template's tile says "Discover"** (`Découvrir`), the merchant's word; "Explore" read
  badly in French.
- **The discount toggle counts too.** `listing_context.count_discounted()` keeps, five minutes
  per site and price list, the result of `query.count_discounted_items()` — one COUNT with the
  listing's own joins (the site's price list, a dearer list, the pricing rules) over the
  standing conditions, the SQL the toggle already ran when ticked, now in
  `ProductQuery._discounted_count_sql()` — and the Pricing Rule and Item Price hooks drop the
  cache. A catalogue view never pays the join; the figure lags a price change by at most the
  cache, and by nothing after a desk save.
