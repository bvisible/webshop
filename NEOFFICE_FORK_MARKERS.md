<!-- //// Neoffice — added file (no upstream equivalent). -->

# Neoffice fork markers — what carries no comment

`bvisible/webshop` diverges from `frappe/webshop`. Every change we made to code
that is not ours carries a `//// Neoffice` comment saying **why**, so that
`grep -rn "////"` maps the whole divergence at the next upstream merge.

This file is the other half of that map: **what cannot carry a comment** — JSON,
compiled catalogues, bundle entry points, images — plus the whitespace-only
divergences no marker can sit on.


## Fifteen types live in `commera` (version-16 only, 2026-12-24)

`Website Item`, `Webshop Settings` and their thirteen child tables are defined in `bvisible/commera`, module « Commera Catalogue »,
with the same tables and rows. What stays here of them: the classes of the shop, which extend Commera's (`override_doctype_class`),
and their form scripts (`public/js/override/`). In version-15 they are still whole here. A change of one of their
`.json` in version-15 stops the carry to version-16, which names the file: take the change in `commera`, by hand. A path that starts
with `commera/` below is in that repository. `webshop/setup/commera_first.py` refuses a `migrate` where Commera is missing, before any
definition is touched.

## Base of the divergence

| | |
|---|---|
| our branch | `bvisible/webshop` `version-15` |
| divergence base | `1a5239d4482800b8fe1cb7d88c4ea0d9e837a03e` — tip of **`frappe/webshop` `develop`** (2026-06-05, "fix: bad import caused due to erpnext refactor (#362)"), fully contained in our branch |
| our commits since | ~495, plus the merge of 2026-12-12 |
| upstream reviewed through | `a1b22e1aac` — tip of `frappe/webshop` `develop` on 2026-09-15, sorted on 2026-10-25 (neoffice-maintenance#1868): 22 commits, **none merged as a block** |
| upstream merged | 2026-12-12, **whole**: upstream's `version-15` line of `frappe/webshop`, tip `a355cdad44` (2026-09-15; 40 commits since the old merge-base `6fc2573eb8`), merged as a block (59 files in conflict, 41 with a real change). It replaces the targeted picks of 2026-12-11. Why this line and not `develop`: it asks Frappe 15 / ERPNext 15 (`requires-python >=3.10`, `required_apps = ["payments", "erpnext"]`), while `develop` asks Frappe 17 / Python 3.14 since #382 (2026-09-15). |
| kept ours at the merge | everything that makes the shop ours: `shop_rights()` / `save_as_shop` (#277, the cart runs as the shop and the customer stays the owner of the quotation: upstream's `system_permissions()` wrapper, backport #405, is **not** taken: every site it wraps is covered, and `cart.py` has no such function), `cart.tax_builder()` (upstream's `TaxService` when the erpnext has one), our stock SQL in `utils/product.py` (reserved quantities, POS invoices not yet consolidated, expired batches; no `Coalesce`), the server-rendered product tile (the 160-line JS template is gone from `grid.js` / `list.js`), our rating block in `macros.html`, `window.product_translations` in `views.js` (a site page has no `__()` catalogue), RediSearch removed (#223), `webshop_settings.json` (byte for byte: upstream adds nothing it does not already carry from `develop` `5c37696b29`), `patches.txt`. Upstream's prettier / ruff pass of 2026-09-15 ("style: run pre-commit") is **not** reformatted into our files where we hold the old form: about 45 hunks keep the old quotes / commas / `.5rem` (`develop` form), so a later merge that touches their neighbourhood will conflict on formatting alone: a one-time mechanical reformat to upstream's style, outside any merge, would end it (Jérémy's call). |
| taken from upstream's `version-15` | the rest, as written: the tab indentation of `payment_request.py` and `validate_duplicate_website_item.py`, `item.py` (`invalidate_cache_for_item` then one `super().on_update()`), `get_parent_item_groups` in `item_group.py` (no divergence left, the #379 marker is gone), the three test lines of 2026-12-11 and the `has_variants` / `Tax Rule` lines of `test_website_item.py`, `test_shopping_cart.py` and `test_product_data_engine.py` (identical to upstream, so unmarked), `before_tests = "webshop.setup.utils.before_tests"` (empties the default customer group: to be replayed on a clone), `_(card.content)` and `_('Search {0}').format(...)` in `macros.html` (the string is in `locale/fr.po`), the CI action versions (`checkout@v7`, `setup-python@v7`, `setup-node@v7`, `cache@v6`), `.backportrc.json` ignore line. |
| **not in `version-15`, to take when we pass to Frappe 16** | the commits only `develop` carries (Frappe 17 / Python 3.14): `16544554b0` #416 payment gateway and account picked in the webshop settings (patch `split_payment_gateway_account_setting`, `cart.py`, `order.js`, the settings JSON / JS); `d68909feaf` #421 removal of the unused Whoosh search (`webshop/legacy_search.py`, which we still ship, and the test that lists it); `cbb674f897` #382 + `433ec59148` #377 project configuration and dependencies (Python 3.14, Frappe 17, pre-commit); `9cc012c0f9` #425 server tests on the pilot. `ea518c2f75` #170 (translation of `address_picker_card.html`) only changes the quotes: the string is already translated. Also `a1b22e1aac`, `80588995e0` and `b2b697361d` exist as backports in `version-15` (they are the `a355cdad44` line above): nothing to take. |

Careful: the branch is called `version-15` but its content is upstream
**`develop`** (up to the tip above), plus upstream's `version-15` line merged whole on
2026-12-12 (`a355cdad44`), plus our work. Before that merge `git merge-base origin/version-15
upstream/version-15` answered `6fc2573eb8` (2025-02-19), sixteen months before the real
divergence point; it now answers `a355cdad44`. The **CI measures an upstream merge from its
upstream side**: every hunk that differs from both `a355cdad44` and the `develop` tip above
must carry a marker (or sit in this manifest). Use the `develop` tip above as the divergence
base when reading history.

---

## Deviation from upstream `version-15` (`a355cdad44`), measured on 2026-12-12, and the condition to remove each part

Measured with `git diff a355cdad44 origin/version-15`, leaving out lock files, translations (`.po`, `.pot`, `.mo`) and the build:

| | Files | Lines |
|---|---|---|
| Added by us, no upstream equivalent | 659 | +114 118 |
| Upstream-owned files we changed | 94 | +22 771 / −2 797 (93 files, +22 413 / −2 439 without whitespace; `webshop/web_template/hero_slider/hero_slider.json` differs by whitespace only) |
| Upstream files we removed (`redisearch_utils.py`, #223) | 1 | −256 |

Markers: 3 889 → 3 908 across the merge (626 files before and after). **What the merge removed on our side because upstream carries it**: the
"taken" and "backport" markers of the picks of 2026-12-11 (5 → 4, in 3 → 2 files), the tab indentation of `payment_request.py` and
`validate_duplicate_website_item.py`, the `get_parent_item_groups` divergence (#379), the `item.py` `on_update` pair, the test lines of 2026-12-11;
upstream's `system_permissions()` (#405) is not carried either, because every place it wraps is already covered by `shop_rights()`.

**The parts we keep, and when each one goes:**

| Part kept | Where | Condition to remove it |
|---|---|---|
| `shop_rights()` / `save_as_shop` (#277): the cart runs as the shop, the customer stays the owner of the quotation | `webshop/webshop/shopping_cart/cart.py` | upstream's cart keeps the customer as owner of the quotation without a wrapper, or its permission model changes at Frappe 16 |
| `cart.tax_builder()` (ERPNext's `TaxService` when it exists) | `webshop/webshop/shopping_cart/cart.py` | upstream builds the cart's taxes through ERPNext's `TaxService` itself |
| Our stock SQL (reserved quantities, POS invoices not yet consolidated, expired batches) | `webshop/webshop/utils/product.py` | upstream's stock read counts those three |
| The product tile rendered by the server, the notes block, `window.product_translations` (a site page has no `__()` catalogue) | `webshop/templates`, `webshop/public/js` | upstream renders its tile on the server, or a site page gets a catalogue |
| RediSearch removed (#223): take OURS at each merge, see "RediSearch removed" below | `webshop/redisearch_utils.py` and its callers | upstream drops RediSearch, or we run it |
| `webshop_settings.json` byte for byte (our fields) | `webshop/webshop/doctype/webshop_settings/` | upstream's JSON carries our fields; each field is listed in the DocType section above |
| Payment on invoice and `Webshopsi Settings` | `webshop/` (no upstream equivalent) | not removable: ours end to end |

## webshop

### DocType / Web Form / Workspace JSON — files we ADD

No upstream equivalent; the whole file is ours.

| file | what it is | commit |
|---|---|---|
| `commera/commera_catalogue/doctype/webshop_payment_method/webshop_payment_method.json` | child table of the checkout tiles: one row per method offered, with its gateway, template path and order | `3bc2d836f1` (2025-02-11), then `5a94882904`, `6dd98db146`, `cb8104c7bd`, `4cfd8ca287` |
| `commera/commera_catalogue/doctype/webshop_trust_item/webshop_trust_item.json` | child table of the trust badges shown in the buy box | `02775e7eaf` (2026-07-06) |
| `commera/commera_catalogue/doctype/gift_card_amount/gift_card_amount.json` | child table of the face values a shop offers for its gift cards | `3bc2d836f1` (2025-02-11) |
| `commera/commera_catalogue/doctype/b2b_customer_group/b2b_customer_group.json` | child table of the customer groups routed to the B2B tunnel | `48e2708353` (2025-03-13) |
| `webshop/webshop/doctype/frequently_bought_together/frequently_bought_together.json` | pairs computed nightly from past orders | `3c1e847e26` (2025-06-24) |
| `webshop/webshop/doctype/cross_sell_offer/cross_sell_offer.json` | cross-sell / order-bump offers, carried by a generated Pricing Rule | `8c29208cca` (2026-09-03) |
| `webshop/webshop/doctype/purchase_follow_up/purchase_follow_up.json` + `_step`, `_entry`, `_log` | per-product purchase follow-up e-mails: the campaign, its steps, the enrolled customers, what was sent | `5d19e3fed9` (2026-09-03) |
| `webshop/webshop/doctype/abandoned_cart_reminder/abandoned_cart_reminder.json` | abandoned-cart reminders | `5d19e3fed9` (2026-09-03) |
| `commera/commera_catalogue/doctype/webshop_warehouse_source/webshop_warehouse_source.json`, `website_item_warehouse_source/website_item_warehouse_source.json` | multi-warehouse: the shop's sources, and the per-product override | `5bf2e88a1b` (2026-08-25), `98bdb60ccf` (2026-08-26) |
| `webshop/webshop/doctype/webshopsi_settings/webshopsi_settings.json`, `webshopsi_country/webshopsi_country.json`, `webshopsi_invoice_installments/webshopsi_invoice_installments.json` | the "Facture" (pay-on-invoice) method, folded in from the standalone `webshopsi_integration` app | `662c26b650` (2026-05-26) |
| `commera/commera_catalogue/doctype/website_item_video/website_item_video.json` | child table of a product's videos (YouTube, Vimeo or a hosted file, title, poster), drawn by the gallery | `b89dd9080b` (2026-09-13) |
| `commera/commera_catalogue/doctype/reseller_catalogue_group/reseller_catalogue_group.json` | child table of the customer groups allowed to use the reseller catalogue, a row of Webshop Settings | reseller catalogue, lot 0 (2026-10-30) |
| `webshop/webshop/doctype/reseller_catalogue_profile/reseller_catalogue_profile.json` | a reseller's brand: logo, colours, contact details and the markup they apply to the prices of their catalogues | reseller catalogue, lot 0 (2026-10-30) |
| `webshop/webshop/doctype/reseller_catalogue/reseller_catalogue.json` | one catalogue a reseller asked for: what it was made from, how far its job is, and its private file (a PDF, a workbook or a CSV; kept 30 days) | reseller catalogue, lots 2 and 3 (2026-10-31) |
| `webshop/webshop/doctype/reseller_feed/reseller_feed.json` | a reseller's product feed: what it is made from, how far its refresh is, and the hashed secret of the address it is read at | reseller catalogue, lot 3 (2026-10-31) |
| `webshop/webshop/doctype/partner_api_access/partner_api_access.json` | a reseller's access to the partner API: the request, what staff allowed, its state and the hash of its key | reseller catalogue, lot 4 (2026-10-31) |
| `webshop/webshop/doctype/partner_api_order/partner_api_order.json` | the order an API call made, found again by the call's idempotency key | reseller catalogue, lot 4 (2026-10-31) |
| `webshop/webshop/doctype/reseller_markup_rule/reseller_markup_rule.json` | a markup of a reseller's own for a category, a brand or a product, a row of their profile | reseller catalogue, lot 5 (2026-10-31) |
| `webshop/webshop/doctype/partner_api_warehouse/partner_api_warehouse.json` | a warehouse the stock quantity of a partner API access is counted in, a row of that access | reseller catalogue, lot 5 (2026-10-31) |
| `webshop/webshop/doctype/shop_assistant_conversation/shop_assistant_conversation.json`, `shop_assistant_message/shop_assistant_message.json` | a visitor's thread with the shop assistant and its messages (what was said, the tokens each turn cost, the tools it used) | the shop assistant (2026-09), indexed and bounded by neoffice-maintenance#2015 (2026-10-30) |
| `webshop/webshop/doctype/shop_assistant_usage_day/shop_assistant_usage_day.json` | one row a day of what the shop assistant was asked, answered and refused, and why (figures only, written each night from the Redis counters) | neoffice-maintenance#2015, lot D (2026-10-30) |
| `webshop/webshop/doctype/shop_assistant_sample/shop_assistant_sample.json` | an anonymised pair of question and answer kept to improve the service; empty until the merchant switches the collection on | neoffice-maintenance#2015, lot E (2026-10-30) |
| `webshop/webshop/assistant/quality/real_outputs.json` | what the shop assistant really answered, each reply read and labelled by a person; the classifier of the quality battery is tested against it (`quality/test_classify.py`) | neoffice-maintenance#2019 (2026-10-30) |
| `webshop/webshop/workspace/webshop/webshop.json` | the "Webshop" desk workspace — a **root** page of the Website module, so the Neoffice sidebar lists it. Its « SEO dashboard » link is a URL (`/app/dashboard-view/Webshop%20SEO`): a Workspace Link accepts DocType, Page, Report or URL, and the `Dashboard` type it had was refused when the hub copied the workspace to an instance (neoffice-maintenance#1278) | `86e2609b57`, `01c6358b19` (2026-09-03), 2026-10-07 |

### DocType JSON — upstream files we MODIFY

These are the ones a merge will conflict on. Fields listed are candidates for
Custom Fields if we ever want to shrink the divergence.

**`commera/commera_catalogue/doctype/website_item/website_item.json`**
(`3bc2d836f1` 2025-02-11 · `31feefcae6` 2026-04-19 · `5bf2e88a1b` 2026-08-25 · `d984eff855` 2026-09-03)
- added: `is_gift_card`; `item_condition`, `condition_grade`, `condition_of_item`,
  `condition_details` (second-hand goods, the /occasions page);
  `image_focus` + `section_break_qjfe` (per-item image focus point, so a cover-fit
  card does not cut a face); `warehouse_sources_mode`,
  `additional_warehouse_sources` (multi-warehouse override); `seo_title`,
  `seo_description`, `seo_ai_assisted`, `seo_ai_assisted_on`, `seo_preview` in the "Search
  and SEO" section (the page's title and description for search engines, seo/page_meta.py,
  and whether Nora wrote them, #691 lot 6, 2026-09-25); `description_ai_assisted` after
  `web_long_description` (Nora's description kept by the merchant, declared to Google
  Shopping as structured_description, seo/feeds/google.py, 2026-09-25); `seo_score_html` at the
  top of "Search and SEO", then `no_product_identifier`, `seo_score`, `seo_score_checked_on`,
  `seo_score_details`, `seo_missing`, `seo_google_status` after `seo_preview` (the product's SEO
  score, computed and stored by seo/score.py, #691 plan note 20, 2026-09-26).
- removed: `column_break_27`, `column_break_11` — layout only, dropped when the
  sections above were inserted.
- `field_order` re-shuffled accordingly.

**`commera/commera_catalogue/doctype/webshop_settings/webshop_settings.json`** (31 commits)
- The merge of upstream's `version-15` (2026-12-12) changes nothing here: its additions (`allow_non_website_items_in_cart_quotation`, `row_format` and the `field_order` entry) already came from `develop` `5c37696b29`; its RediSearch help link (`7389a70ce7`) edits `redisearch_warning`, a field we removed (#223).
- **Structure**: the single was re-cut into five tabs — `tab_general`,
  `tab_filters`, `tab_cart`, `tab_features`, `tab_emails` (+ `tab_advanced`) —
  because it had become one unreadable column (`2363401845`, 2025-12-15).
  `field_order` is therefore fully rewritten: **expect a conflict here at the
  merge and resolve by re-applying upstream's new fields into our tabs**, never
  by taking upstream's `field_order` whole.
- **Added, by feature**: listing (`default_view_type`, `default_product_sort`,
  `enable_infinite_scroll`, `enable_tag_filters`, `enable_price_filter`,
  `enable_stock_filter`, `stock_filter_default_checked`, `compare_at_price_list`,
  `category_order_section`/`category_order_html`); images
  (`product_image_section`, `product_image_fit`, `product_image_aspect_ratio`);
  cart & checkout (`enable_guest_cart`, `guest_customer`, `enable_checkout_page`,
  `payment_methods_section`, `payment_methods`, `quotation_terms`,
  `checkout_cgv`, `hide_currency_symbol_in_shop`); gift cards
  (`gift_cards_section`, `enable_gift_cards`, `gift_card_template`,
  `enable_custom_amount`, `gift_card_amounts`, `number_of_valid_months`,
  `gift_card_notification`); loyalty (`loyalty_program_section`,
  `enable_loyalty_points`, `loyalty_program`, `show_loyalty_points_for_guests`,
  `loyalty_points_conversion_text`, `loyalty_points_earned_text`); B2B
  (`activate_b2b_checkout`, `b2b_customer_group`); recommendations
  (`enable_frequently_bought_together`); SEO (`sitemap_section`, `sitemap_info`,
  `sitemap_last_generated`, `regenerate_sitemap`); maintenance
  (`maintenance_mode_section`, `maintenance_website`, `maintenance_webshop`,
  `redirect_to_login`, `maintenance_message`, `maintenance_end_time`,
  `allow_system_users_during_maintenance`); trust badges
  (`trust_badges_section`, `trust_items`); multi-warehouse
  (`multi_warehouse_section`, `enable_multi_warehouse`,
  `enable_supplier_procurement`, `procurement_mode`, `warehouse_sources_section`,
  `warehouse_sources`, `reserve_stock_on_receipt`, `delivery_holiday_list`);
  e-mails (`abandoned_cart_section` + its delays/template/incentive fields,
  `follow_up_section`, `enable_purchase_follow_ups`, `follow_up_audience`,
  `follow_up_status`, `follow_up_note`); reseller catalogue (`tab_reseller_catalogue`,
  `product_sheet_section`, `enable_product_sheet`, `reseller_catalogue_section`, `enable_reseller_catalogue`,
  `reseller_catalogue_groups`, `catalogue_credit_text`).
- **Removed**: `search_index_fields`, `item_search_settings_section`,
  `is_redisearch_loaded`, `redisearch_warning`, `is_redisearch_enabled` —
  RediSearch was disabled in favour of plain SQL search (`c54680b459` /
  `e580d79023`, 2025-12-15), and the settings that configured it were dead
  controls. **If upstream keeps RediSearch, this is a real conflict**: the code
  that read those fields is gone from our `query.py` too.
- **Changed** (label / depends_on / placement only):
  `filter_categories_section`, `checkout_settings_section`,
  `payment_success_url`, `payment_gateway_account`, `shop_by_category_section`,
  `add_ons_section`, `guest_display_settings_section`.

**`webshop/webshop/doctype/item_review/item_review.json`**
- added: `verified_purchase` — a review coming from a purchase follow-up e-mail
  is flagged, so the shop can say the buyer really bought the product
  (`5d19e3fed9`, 2026-09-03). `field_order` follows.

### Payment templates — the `.json` companion of each tile

`webshop/templates/payments/{stripe,paypal,wallee,twint,payrexx,webshopsi}.json`
— all **added**. Each one declares the tile to the checkout (gateway, template
path, assets); `stripe.json` declares no more than its ids since 2026-12-28: the card
is typed on the payment page of our `payments` fork, not in the tile. Upstream's shop redirects to the `payments` app's own gateway
page and has no tile registry.
`stripe` / `paypal`: `3bc2d836f1` (2025-02-11) · `wallee`: `043924b1d5`
(2025-12-10) · `twint`: `7edfb905be` (2026-05-19) · `webshopsi`: `662c26b650`
(2026-05-26) · `payrexx`: `77e7ed3c19` (2026-08-11).

### Bundle entry point

`webshop/public/web.bundle.js` — **modified**, +4 imports of ours (`auth_dialog`, `cross_sell`, `opening_hours`, `assistant`), without the `;` and the double quotes of upstream's prettier pass of 2026-09-15; the `import "./js/init";` line is upstream's. It is a bench bundle
manifest (a list of `import` lines), which the marker checker treats as a built
asset; a comment in it would be flagged as non-comment. We add the imports of
`auth_dialog.js`, the no-jQuery search and the cross-sell script
(`3bc2d836f1` 2025-02-11 · `48e2708353` 2025-03-13 · `8c29208cca` 2026-09-03).

### Translations

`webshop/locale/fr.po` and `webshop/locale/main.pot` — **added**. Upstream
webshop ships no catalogue at all; ours carries the French of the whole shop,
including the strings of every feature listed above (`9ec1affe61`, 2025-12-15,
then `1dda347838`, `21c5098419`, `bcf0b88d5c`, `71ce1a8666`, `7f870f6d13`,
`bbeaf84421`, `2a305d1676`, `34e556bc99`, `c622b6bec8`). PO only — never a
`translations/*.csv` (Frappe loads `locale/*.po` first, so a fix applied only to
the CSV is silently ignored).

### Test suite manifest

`tests/e2e/package.json` — **added** with the Playwright suite (`36c14da9a6` /
`1c36a8f365`, 2026-08-27; multi-site specs `d6018e6311`, 2026-08-28).

`tests/e2e/visual/pages.json` — **added** with the visual harness (`09efa8999e`,
2026-09-11): the pages it captures and audits, with the viewports; the product routes name
items published on the development instance (`product_mosaic`, `product_full`,
`product_variable` added on 2026-09-12 for the Modern product page).

---

## Whitespace-only divergences

No marker can sit on these; they are recorded here so a merge conflict on them
is recognised for what it is.

- **`webshop/webshop/utils/portal.py`** — the file differs from upstream by
  indentation only (`git diff -w` is empty). Resolve any conflict by taking
  upstream's content.
- **Trailing newline REMOVED by us** (upstream ends the file with a newline,
  ours does not): `webshop/hooks.py`, `webshop/templates/pages/cart.js`,
  `webshop/webshop/product_data_engine/filters.py`,
  `webshop/webshop/utils/portal.py`. Accidental — an editor without
  `insert_final_newline`. Harmless, but it makes the last line of each of those
  files show as changed in every merge.
- **Trailing newline ADDED by us** (upstream file had none):
  `webshop/patches.txt`, `webshop/public/scss/webshop-web.bundle.scss`,
  `webshop/public/scss/webshop_cart.scss`,
  `webshop/webshop/shopping_cart/cart.py`,
  `commera/commera_catalogue/doctype/website_item/website_item_list.js`,
  `webshop/www/shop-by-category/index.js`, and the three DocType JSONs above.
- **Tabs**: since upstream's `ebc1b8347c` its `version-15` line is in tabs too; `webshop/hooks.py`, `payment_request.py` and `validate_duplicate_website_item.py` follow it. No divergence left on that point.
- **Old form kept (no marker possible)**: our hunks keep the pre-prettier form (single quotes, no trailing comma, `.5rem`, upper-case hex) in `public/scss/webshop_cart.scss`, `public/js/product_ui/views.js`, `templates/generators/item/item_inquiry.js`, `templates/pages/cart.js`, `templates/pages/order.js`, `public/js/shopping_cart.js`, `www/all-products/index.js` and `templates/generators/item/item_configure.js`; the rest of each file is upstream's new form.

---

## Hunks that cannot physically carry a marker

Sixteen changed lines sit **inside a JavaScript template literal** (or, for the
last one, inside a Python docstring), more than three lines from its opening
statement. A `//// Neoffice` comment placed there would be rendered into the
page's HTML — it would be a change to the output, not a comment — so the rule
"comments only" and the rule "every hunk carries a marker" cannot both hold.
They are recorded here instead. The surrounding block always carries its own
marker; these lines belong to it.

| file:line | what it is |
|---|---|
| `webshop/public/js/product_ui/grid.js:251` | `- 20%` instead of upstream's `20% OFF` (label dropped rather than translated: this bundle has no `__()`) |
| `webshop/public/js/product_ui/grid.js:353` | "Explore" read from `window.product_translations` |
| `webshop/public/js/product_ui/grid.js:368` | "Add to Cart" / "Add to Quote" read from `window.product_translations` |
| `webshop/public/js/product_ui/grid.js:377` | "Go to Cart" / "Go to Quote", same |
| `webshop/public/js/product_ui/list.js:105` | the Cover/Contain fit style on the row image |
| `webshop/public/js/product_ui/list.js:203` | `- 20%` instead of `20% OFF` |
| `webshop/public/js/product_ui/list.js:293` | "Available on backorder", same translation channel |
| `webshop/public/js/product_ui/list.js:313` | "In stock", same |
| `webshop/public/js/product_ui/list.js:355` | "Explore", same |
| `webshop/public/js/product_ui/list.js:372` | "Add to Cart" / "Add to Quote", same |
| `webshop/public/js/product_ui/list.js:386` | "Go to Cart" / "Go to Quote", same |
| `webshop/public/js/product_ui/search.js:319` | `.product-name-result` class on the dropdown result title |
| `webshop/public/js/product_ui/search.js:321` | the price block added to a dropdown result |
| `webshop/public/js/product_ui/views.js:912` | translated placeholder of the search box |
| `webshop/public/js/product_ui/views.js:2034` | translated "No products found" empty state |
| `webshop/webshop/product_data_engine/query.py:90` | the `sort_order` line of `ProductQuery.query()`'s docstring (sorting is ours) |

The eleven `window.product_translations` lines all have one cause, stated at
length on the markers around them: `dd08553e88` (2025-12-15) replaced Frappe's
`__()` with `window.product_translations` in these bundles, because `__()` is
not loaded on the shop's public pages and every label came out in English on a
French shop.

---

## What is deliberately NOT marked

- `.github/**` — CI is ours end to end (`79e90016ab`, 2026-08-29: the workflow
  had never fired on this fork; `afd45bdf6b`, 2026-09-03: fleet CI wave 2;
  `55915ddf1e`: this very marker workflow). The two deleted files
  `.github/helper/install.sh` and `.github/helper/site_config_mariadb.json` went
  with upstream's own CI rewrite.
- `webshop/public/dist/**` — build output, git-ignored.

---

## Contracts (what an upstream merge must not undo)

A `//// Neoffice` marker explains a change; it does not stop the next merge from bringing the upstream rule back without a
conflict. Each row below is a decision this fork keeps on purpose and the CI judges at every push
(`scripts/fork_contracts.py` of `neoffice-ci`). Red: remove the upstream change again, with its marker, or edit the row and
say why; never delete a row to get a green run.

| Contract | Rule | Pattern | Why |
| --- | --- | --- | --- |
| `webshop/hooks.py` | absent | `"source": "/home"` | 15.12.2026: a redirect from `/home` to the shop sent every reader there, colleagues included, and hid the address from the desk's home (« Mon espace »); the Neoffice theme answers `/home` by who asks. `/homepage` stays. |

## Auto-marked (fork-markers workflow)

- `commera/commera_catalogue/doctype/store_closure/store_closure.json` — new child table (`from_date`, `to_date`, `label`) of exceptional store closures, shown on `/store-hours` and the public opening-hours block — no upstream equivalent (afaa23b6d8 "feat(magasin): les horaires d'ouverture, saisis dans les réglages et affichés partout")
- `commera/commera_catalogue/doctype/store_opening_hours/store_opening_hours.json` — new child table (`weekday`, `opens`, `closes`), one row per opening range (two for a day with a lunch break) — no upstream equivalent (afaa23b6d8 "feat(magasin): les horaires d'ouverture, saisis dans les réglages et affichés partout")
- `webshop/webshop/report/shop_assistant_usage/shop_assistant_usage.json` — new report (by day or by customer, with the estimated cost) that the assistant service is billed from — no upstream equivalent (84412d0bec "feat(assistant): rapport d'usage, purge de nuit, conversations sur la fiche client")
- `webshop/webshop/report/visits_from_ai_assistants/visits_from_ai_assistants.json` — new report: the visits AI assistants sent (by referrer host or utm_source, from Web Page View), by assistant, page or day — the measure of the GEO work, neoffice-maintenance#691 lot 4 — no upstream equivalent
- `webshop/webshop/report/catalogue_ready_for_google/catalogue_ready_for_google.json` — new prepared report: every published product of a site as the Google feed sees it (sent, or left out and why) with what would make its listing better — neoffice-maintenance#691 lot 6 — no upstream equivalent
- `webshop/webshop/doctype/webshop_seo_snapshot/webshop_seo_snapshot.json` — new DocType: one site's SEO figures of the day (products, average score, sent to Google Shopping, without a description, an identifier or picture descriptions), written every night by `seo/score.py` and kept 400 days — neoffice-maintenance#691, plan note 20 — no upstream equivalent
- `webshop/webshop/dashboard_chart_source/webshop_seo_score_bands/webshop_seo_score_bands.json`, `webshop/webshop/dashboard_chart_source/webshop_google_shopping_status/webshop_google_shopping_status.json`, `webshop/webshop/dashboard_chart_source/webshop_seo_score_history/webshop_seo_score_history.json` — new chart sources: published products by band of SEO score, by what Google Shopping gets of them, and the average score on each measured day (#691, plan note 20) — no upstream equivalent
- `webshop/webshop/dashboard_chart/products_by_seo_score/products_by_seo_score.json`, `webshop/webshop/dashboard_chart/google_shopping_status/google_shopping_status.json`, `webshop/webshop/dashboard_chart/average_seo_score/average_seo_score.json` — the Webshop workspace's SEO charts (the two sources above, and the average score over time from the snapshots) — no upstream equivalent
- `webshop/webshop/webshop_dashboard/webshop_seo/webshop_seo.json` — the "Webshop SEO" dashboard: the SEO charts and cards on one page, reached from the workspace (the Neoffice theme's module home draws cards and links but no chart) — no upstream equivalent
- `webshop/webshop/number_card/average_seo_score/average_seo_score.json`, `webshop/webshop/number_card/products_sent_to_google_shopping/products_sent_to_google_shopping.json`, `webshop/webshop/number_card/products_without_a_description/products_without_a_description.json`, `webshop/webshop/number_card/products_without_gtin_or_reference/products_without_gtin_or_reference.json`, `webshop/webshop/number_card/products_without_picture_descriptions/products_without_picture_descriptions.json` — the Webshop workspace's SEO number cards, counted on the fields the score stores on Website Item — no upstream equivalent

---

## Path index

Every path covered above, spelled in full (the marker checker matches literally).

```
tests/e2e/package.json
tests/e2e/visual/pages.json
webshop/locale/fr.po
webshop/locale/main.pot
webshop/public/web.bundle.js
webshop/templates/payments/paypal.json
webshop/templates/payments/payrexx.json
webshop/templates/payments/stripe.json
webshop/templates/payments/twint.json
webshop/templates/payments/wallee.json
webshop/templates/payments/webshopsi.json
webshop/webshop/dashboard_chart/average_seo_score/average_seo_score.json
webshop/webshop/dashboard_chart/google_shopping_status/google_shopping_status.json
webshop/webshop/dashboard_chart/products_by_seo_score/products_by_seo_score.json
webshop/webshop/dashboard_chart_source/webshop_google_shopping_status/webshop_google_shopping_status.json
webshop/webshop/dashboard_chart_source/webshop_seo_score_bands/webshop_seo_score_bands.json
webshop/webshop/dashboard_chart_source/webshop_seo_score_history/webshop_seo_score_history.json
webshop/webshop/doctype/abandoned_cart_reminder/abandoned_cart_reminder.json
commera/commera_catalogue/doctype/b2b_customer_group/b2b_customer_group.json
webshop/webshop/doctype/cross_sell_offer/cross_sell_offer.json
webshop/webshop/doctype/frequently_bought_together/frequently_bought_together.json
commera/commera_catalogue/doctype/gift_card_amount/gift_card_amount.json
webshop/webshop/doctype/item_review/item_review.json
webshop/webshop/doctype/purchase_follow_up/purchase_follow_up.json
webshop/webshop/doctype/purchase_follow_up_entry/purchase_follow_up_entry.json
webshop/webshop/doctype/purchase_follow_up_log/purchase_follow_up_log.json
webshop/webshop/doctype/purchase_follow_up_step/purchase_follow_up_step.json
commera/commera_catalogue/doctype/reseller_catalogue_group/reseller_catalogue_group.json
webshop/webshop/doctype/reseller_catalogue_profile/reseller_catalogue_profile.json
webshop/webshop/doctype/reseller_catalogue/reseller_catalogue.json
webshop/webshop/doctype/reseller_feed/reseller_feed.json
webshop/webshop/doctype/partner_api_access/partner_api_access.json
webshop/webshop/doctype/partner_api_order/partner_api_order.json
webshop/webshop/doctype/reseller_markup_rule/reseller_markup_rule.json
webshop/webshop/doctype/partner_api_warehouse/partner_api_warehouse.json
webshop/webshop/doctype/shop_assistant_conversation/shop_assistant_conversation.json
webshop/webshop/doctype/shop_assistant_message/shop_assistant_message.json
webshop/webshop/doctype/shop_assistant_sample/shop_assistant_sample.json
webshop/webshop/doctype/shop_assistant_usage_day/shop_assistant_usage_day.json
commera/commera_catalogue/doctype/store_closure/store_closure.json
commera/commera_catalogue/doctype/store_opening_hours/store_opening_hours.json
commera/commera_catalogue/doctype/webshop_payment_method/webshop_payment_method.json
webshop/webshop/doctype/webshop_seo_snapshot/webshop_seo_snapshot.json
commera/commera_catalogue/doctype/webshop_settings/webshop_settings.json
commera/commera_catalogue/doctype/webshop_trust_item/webshop_trust_item.json
commera/commera_catalogue/doctype/webshop_warehouse_source/webshop_warehouse_source.json
webshop/webshop/doctype/webshopsi_country/webshopsi_country.json
webshop/webshop/doctype/webshopsi_invoice_installments/webshopsi_invoice_installments.json
webshop/webshop/doctype/webshopsi_settings/webshopsi_settings.json
commera/commera_catalogue/doctype/website_item/website_item.json
commera/commera_catalogue/doctype/website_item_video/website_item_video.json
commera/commera_catalogue/doctype/website_item_warehouse_source/website_item_warehouse_source.json
webshop/webshop/number_card/average_seo_score/average_seo_score.json
webshop/webshop/number_card/products_sent_to_google_shopping/products_sent_to_google_shopping.json
webshop/webshop/number_card/products_without_a_description/products_without_a_description.json
webshop/webshop/number_card/products_without_gtin_or_reference/products_without_gtin_or_reference.json
webshop/webshop/number_card/products_without_picture_descriptions/products_without_picture_descriptions.json
webshop/webshop/report/catalogue_ready_for_google/catalogue_ready_for_google.json
webshop/webshop/report/shop_assistant_unanswered_questions/shop_assistant_unanswered_questions.json
webshop/webshop/report/shop_assistant_usage/shop_assistant_usage.json
webshop/webshop/report/visits_from_ai_assistants/visits_from_ai_assistants.json
webshop/webshop/webshop_dashboard/webshop_seo/webshop_seo.json
webshop/webshop/workspace/webshop/webshop.json
```

### RediSearch removed (2026-09-05, tracker #223) — take OURS at the merge

`webshop/webshop/redisearch_utils.py` is **deleted**, with its hook and every call site:
`hooks.py` (`after_clear_cache`), `doctype/website_item/website_item.py` (3 calls + import),
`doctype/webshop_settings/webshop_settings.py` (`is_redisearch_loaded`, a write to a field the
JSON no longer has), `templates/pages/product_search.py` (imports, the always-true
`is_redisearch_enabled()` guard in `get_category_suggestions`, the unreachable autocomplete tail,
the unused `Query` import and `convert_to_dict`).

Why: the module was disabled in 2025-12-15 and **no fleet bench carried an index** — measured on
2026-09-05 with `MODULE LIST` + `FT._LIST` on every active instance (15 dedicated benches hold only
`helpdesk_idx`, the 4 Lite tenants have no module at all).

**Upstream `frappe/webshop` still ships RediSearch** (`develop` and `version-15` both; merged on 2026-12-12 with `redisearch_utils.py` deleted again), so all these files conflict at the next
merge. Resolve them in favour of OURS: the feature is gone on purpose, not lost. The only survivor is
the `from_redisearch: False` key in the `product_search` payload, kept for the response contract.

### English msgids instead of French source strings (2026-10-04)

House rule: the source text of a translatable string is English; the French lives in the
catalogue and the French screen is unchanged. JSON and `.po` files cannot carry a comment, so
those edits are recorded here (the code edits are marked in place with `//// Neoffice`).

- `webshop/locale/fr.po` — 52 entries whose msgid was the French source text of the shop assistant, the B2B checkout, the terms page and the cart drawer are renamed to their English msgid (or dropped when that msgid already existed with the same French); an empty msgstr was filled with the French that was served before. The templates and Python that call them are marked in place.
