---
paths:
  - "webshop/webshop/quick_order/**"
  - "webshop/www/quick-order/**"
  - "webshop/public/scss/webshop_quick_order.scss"
  - "webshop/webshop/utils/{order_export,customer_pricing}.py"
  - "tests/e2e/specs/10-quick-order.spec.js"
---
<!-- //// Neoffice — added file (no upstream equivalent): the page a customer restocks from, its prices, its batch and its spreadsheet. -->

### The quick order

`/quick-order` (`www/quick-order/`, `webshop/webshop/quick_order/api.py`) is
the page a customer restocks from: type a reference, a name or a barcode, the
model's colour × size grid opens, quantities go in at the keyboard, each grid
has its own "add to cart" and one "send everything" writes the whole draft.
It is open to whoever may fill a cart on this site — `require_shopper()`: any
signed-in customer, and an anonymous visitor where the shop allows a guest
cart and the site is not reserved for business accounts — because nothing in
it is professional but the pace. Everything in the module is scoped the same
way as the catalogue: a published Website Item, visible on this site
(`excluded_item_names()`), priced at the site's tariff
(`effective_price_list()`), stocked by the shop's own rule. The draft lives in
the browser (`localStorage`, per user and site, seven days) until it is sent;
the cart is the state afterwards. A guest's batch goes through
`create_guest_quotation`, the cart's own rebuild-from-list path.

> **`get_variant_matrix` of `neoffice_theme` answers 403 to a Website User** —
> it needs the desk's read permission on Item, correctly. `get_matrix()` is its
> portal counterpart: same shape, built from the Website Item and the variants
> cache, sizes sorted by the theme's `_smart_sort_values` when the app is
> installed and by the attribute master otherwise. Every dict names its fields;
> no buying price, no valuation, no supplier field can leave.

> **The batch goes through the rule of "add to cart", not a copy of it.**
> `validate_cart_line()` and `available_cart_qty()` were split out of
> `update_cart` for this — `update_cart` calls them and behaves as before
> (same messages). `add_lines()` validates every line, loads the customer's
> quotation once, merges, saves once. What the shop cannot serve is capped and
> named (`capped`), what it cannot sell here is refused and named (`refused`);
> a valid line is never held back by a refused one.

> **Upstream ERPNext version-15 checks Item and Account permissions inside the
> quotation's validate** (`get_item_details`, `get_party_account`) — a portal
> customer holds neither, so their own cart cannot be priced or saved on a stock
> site (the CI). The fleet's fork has neither check yet. `add_lines()` prices
> and saves through `_save_on_behalf()` — the shop's rights, the customer's
> `owner`/`modified_by` put back — and the classic cart does the same
> through `shopping_cart/shop_rights.py` (`shop_rights()`, `save_as_shop()`, neoffice-maintenance#277).

> **`get_web_items_qty_in_stock()`** (`utils/product.py`) is the bulk version
> of the shop's stock rule — same SQL, one query per warehouse for thirty
> variants instead of thirty calls. With multi-warehouse on, the grid shows
> `get_aggregate_stock()` per variant, the figure the cart will honour.

> **The grid prices what the cart will charge.** `customer_price_list()` is
> `_set_price_list()`, the cart's own resolution — the site's tariff, else the
> customer's default list (or their group's), else the shop's — and every
> variant goes through ERPNext's `get_price()` with the customer's group and
> party, so the shop's pricing rules apply as on the product page. A rule shows
> as the list price struck through next to the price. Measured on osiris: a
> plain customer sees 99.80 → 89.82, a reseller whose Customer carries
> `default_price_list = Vente B2B` sees 79.80 → 71.82, and both carts bill
> exactly that.

> **Upstream's `get_price` crashes on a priced item with no pricing rule.** It
> sets `mrp` only inside `if pricing_rule:`, then reads it two lines later — so
> on a *stock* ERPNext, any item that has a price and matches no rule (the common
> case) raises `UnboundLocalError`. Our erpnext fork captures `mrp` before that
> block, so nothing shows on the fleet; it only bites the CI. This is a *second*
> upstream gap, separate from the missing `warehouse` keyword (which raises
> `TypeError`) — code that must hold on stock ERPNext has to catch **both**.
> `_price_of` falls back to the plain Item Price rate (`raw_price` of `utils/customer_pricing.py`): no rule
> means no discount, so the list rate is exactly what the cart carries. Drop the
> shim once the CI's ERPNext carries the fork's `get_price`.

**The way in from the catalogue.** A quiet link next to the search box (`.wsp-quick-order-link`,
`views.js` `prepare_search`), offered by `listing_context.quick_order_url()` to whoever may use
the page — `quick_order_offered()`: require_shopper's rule without its side effect, since
`get_party()` creates a customer for an account that has none and a page view must never do that.

**The order as a spreadsheet.** `utils/order_export.py` → `download_order_xlsx`
(GET, `doctype` + `name`): a bold header row, one line per item with code,
name, the variants' attribute columns, barcode, quantity, unit, rate and
amount, then a summary block (order, date, customer, status, currency, totals).
Same permission as the order page (`frappe.has_website_permission`); anybody
else gets 403. Linked from the order page's Actions menu and from the thank-you
page, for every customer.

Tests: `quick_order/test_quick_order.py` (the gate for a customer, a visitor
and an account without customer, search by code, name and barcode, site
scoping, tariff of the site, the batch and its capping — all with an in-memory
Webshop Settings and a fake Website Profile on `frappe.local`, nothing written
to the Single) and `tests/e2e/specs/10-quick-order.spec.js` (`b2b` types,
reloads and sends; `client` is served; `invite` fills a guest cart where the
shop sells to visitors, and is sent to sign in elsewhere).
