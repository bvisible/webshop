---
paths:
  - "webshop/webshop/product_data_engine/**"
  - "webshop/www/{all-products,shop-by-category,occasions,brand}/**"
  - "webshop/public/js/product_ui/**"
  - "webshop/public/scss/webshop_{catalogue,price_slider}.scss"
  - "webshop/templates/generators/item_group.html"
  - "webshop/webshop/doctype/override_doctype/item_group.py"
  - "webshop/webshop/tests/test_shop_by_category.py"
---
<!-- //// Neoffice — added file (no upstream equivalent): the catalogue, its filters and the category page read one scope. -->

### One scope for a listing (2026-09-24, neoffice-maintenance#737)

**Every SQL path of the grid reads `ProductQuery.where_conditions`, and every facet reads
`ProductFiltersBuilder.scope()`.** Each path used to write its own WHERE clause and none rendered
all the filters: sorted by price, a category of 12 products listed the whole catalogue (306), and a
two-word search too; the discount tick dropped the category and the search; a category's OR leg
shared one OR list with a one-word search and the tags, so a search inside a category returned their
union, and a two-word one raised. The facets each built their own copy of the scope: a brand's page
offered the whole catalogue's categories, counted over the whole shop, and the brand facet counted
the variants the grid hides.

- A new SQL path renders `where_conditions(prefix)` with its own table alias — never its own loop
  over `self.filters`. OR groups live in `self.or_groups` (one list per group, the groups ANDed);
  the search is `_search_words` × `_search_fields`, rendered with the query's alias (a bare
  `item_code` is ambiguous next to `tabItem Price`). Only real columns are rendered (`_is_column`),
  `not set` reads NULL and `""` as the ORM does, an empty `IN` list selects nothing.
- A new facet starts from `scope()`: the catalogue's scope with the listing's locked facets
  (`catalogue_scope.visible_item_filters(locks)`) and, on a category page, the category as its
  grid reads it (`ProductQuery.item_group_or_filters`, which descends whatever
  `include_descendants` says). A locked facet is not offered. The price slider reads the locks and
  every plain field the grid filters on (`price_scope_conditions`); the second-hand and discount
  toggles count inside the locks and the category (`count_second_hand`, `count_discounted`, one
  cached figure per listing).
- `test_listing_scope.py` holds the invariant on a small catalogue: every sort order lists the same
  products, and every facet counts what its tick lists, variants shown and hidden. Measure a change
  the same way on a real site: compare the first pages' item codes (a hash per listing, sort and
  page) before and after — they must match wherever there was no defect.

> **`frappe.generate_hash(txt)` ignores `txt` on v15**: it returns a random token. A cache key
> built from it is new at every call, so the cache never hits. Hash with `hashlib`.

### The category page

`/shop-by-category` (`www/shop-by-category/`) draws one tab per filter field of
Webshop Settings, and a card per value. **It has to build what the sidebar facets
build** (`product_data_engine/filters.py`) — they had drifted, and the page had no
test at all until 2026-09-10.

> **A website page that raises answers 403.** The controller read a **Select**
> field's `.options` as a doctype name, so `frappe.get_meta("New\nRefurbished\n
> Second-hand")` raised outside the function's only try — and the whole page read
> "Non autorisé" to every visitor of every shop whose filters include the Condition
> field. One misconfigured filter now costs its own tab: an absent field, a deleted
> link doctype, a Table MultiSelect with no mandatory Link (which left `doctype`
> unbound, or carrying the PREVIOUS tab's).

> **A card is a promise that something is behind it.** `show_in_website` says a
> record MAY appear, never that the shop has anything to put in it.
> `_carried_values()` is the catalogue's own scope — published, visible on this
> site, gift cards out when they are off, variants out when hidden — and groups,
> brands and collections all go through it. A parent group whose child carries
> items stays, as in the facet. On a B2B shop with gift cards switched off, the
> first card used to read "Carte cadeau" and led nowhere: **an item group is not an
> item**, so the gift-card switch had never reached it.

> **`select_facet_is_useful()`** (in `filters.py`) is the one rule deciding whether
> a Select facet offers a choice. It used to live unnamed inside
> `get_field_filters`, so this page offered a "Condition" tab holding the single
> card "New" while the sidebar showed no Condition facet at all.

> **`frappe._()` resolves nothing on a website page** — no `__()` catalogue there.
> The page carries its own `window.product_translations`, filled server-side, like
> every other webshop page. And `context.title` is what the theme prints as the
> heading AND the last breadcrumb; leave it unset and Frappe writes the route name.

> **`frappe.get_app_path("webshop", "www", "shop-by-category", …)` scrubs the
> segments it is handed** and looks for `shop_by_category`. The module cannot be
> imported either — a hyphen is not an identifier — so its test loads it with
> `importlib.util.spec_from_file_location`.

> **The block carries no title, and `index.js` no longer anchors on one.** It used
> to print an `<h2 class="section-title">` repeating the page's own H1 and its last
> breadcrumb — the same three words three times — which `index.js` then used as the
> insertion point for its toolbar. `title` is optional in Frappe's "Section with
> Tabs" template; the toolbar is prepended to `.category-tabs` instead. Roughly
> 130 px of empty page came back: that heading (53), the tab block's `mt-12` (48,
> nested as `.category-tabs > section.section > .mt-12`, so a child selector misses
> it) and the slideshow wrapper, which kept its 2rem bottom margin on every shop
> that has no slideshow.

> **Each card prints how many products it holds** (`_carried_counts`, one grouped
> query, the same scope as the facets, so the same figure). A group answers for its
> whole subtree, since the facet keeps a group carrying items AND its ancestors.
> The search and the sort therefore read `data-name`, not the card's text — looking
> for "7" used to match every category holding seven things. And "Default" now
> restores the server's order (each card remembers its index): it used to re-insert
> the cards in their CURRENT order, so A-Z was a one-way door.

### Attribute filters on a shop that lists models (2026-11-24, neoffice-maintenance#3337)

**A shop can list the model only**: one card per model, its sizes and colours on variants that have no card. Upstream's
attribute facet read the rows of the listed items themselves, which on such a shop hold no value: it offered nothing and a
tick found nothing. `product_data_engine/model_attributes.py` reads the live variants of the listed models instead, in
the facet (`get_attribute_filters`) and in the tick (`query_items_with_attributes`), **in one query for all the models,
never one per card**; a tick lists the models that have ONE variant carrying every ticked value (« M » and « red » ask for
a red M). A variant that has a card of its own stays a card of its own (the model is not listed twice for it), a disabled
one is not offered, a model's own rows are never offered, and where the shop shows only what is in stock
(neoffice_theme's `neo_show_only_in_stock`) or the visitor ticked « in stock », the variant must be one that can be
bought. `hide_variants` keeps its exclusion with the attribute filters (Webshop Settings refuses both) and nothing here
runs for it. The gender of a product is a Select field of the Website Item that neoffice_theme makes (`neo_gender`),
offered as a filter field like the brand. Test: `product_data_engine/test_model_attribute_filters.py`.

### The filters' controls

> **Filters in a drawer on every screen** is a Webshop Settings check (`filters_in_drawer`,
> off by default): the listing's `body_class` gains `wsp-filters-drawer`, and the
> stylesheet applies the phone's drawer rules — one `@mixin` in `webshop_catalogue.scss`,
> included under the phone's media query and under that class — at every width, gives the
> sidebar's column back to the products and shows the Filters button. The wide-screen
> sticky sidebar rule carries the id, so the drawer-mode rule carries it too.

> **`bind_price_filters` runs again after every filter change, so it must bind once.**
> The slider's bounds follow the result set, and the rebind stacked a new set of
> handlers with stale bounds on the same handles and inputs each time: after a few
> filters a drag fought itself. Namespaced events (`.wspPrice`) are removed before
> binding, the restored range is clamped to the current bounds, and the track is inset
> by half a handle so the handles stay inside the sidebar (2026-09-13).
