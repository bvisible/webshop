---
paths:
  - "webshop/webshop/utils/{cross_sell,follow_ups,test_follow_ups,abandoned_carts}.py"
  - "webshop/public/js/cross_sell.js"
  - "webshop/public/js/override/cross_sell_trigger.js"
  - "webshop/webshop/doctype/{cross_sell_offer,abandoned_cart_reminder}/**"
  - "webshop/webshop/doctype/purchase_follow_up*/**"
---
<!-- //// Neoffice — added file (no upstream equivalent): cross-sell offers, purchase follow-ups and abandoned-cart reminders. -->

### Cross-sell offers and the order bump

`Cross Sell Offer`: "when the cart holds A (item, group or brand), propose B
with an advantage". **The advantage is a Pricing Rule generated from the
offer** (`apply_rule_on_other`, or a free item): ERPNext prices B in the cart,
the order and the invoice, and drops the discount when A leaves. No second
pricing engine. `webshop/utils/cross_sell.py` answers `get_offers(placement)`
and `accept_offer()`; `public/js/cross_sell.js` draws the four placements
(product page, cart page, drawer, checkout bump) with labels sent by the server
(website pages have no `__()` catalogue). The drawer of a Builder shop is not
webshop's: `builder/templates/includes/header_footer/components/cart_drawer.html`
(the `builder` fork) calls `webshop.cross_sell.load` itself — after the window's
`load` event, because that script runs in the header before this bundle.

> Three things the ERPNext fork had to learn (all marked `#//// Neoffice`,
> `accounts_controller.py` and `pricing_rule/utils.py`): a discount-on-other-item
> rule discounted the **trigger** row too on a server-created document; it
> applied **without a document** (the catalogue price of both A and B showed
> the discount); and two rules that tie made the cart **refuse to save**.
> Generated rules carry `apply_multiple_pricing_rules` so two offers on one
> trigger coexist; `discount_query.py` ignores them.

> A Link field named `customer_group` receives the session default at insert
> time (Selling Settings) — the offer's field is `only_customer_group`.

### Purchase follow-ups and abandoned carts

`Purchase Follow-up` (the flow: after a purchase of X, these Email Templates,
N days later) enrols one `Purchase Follow-up Entry` per order and item on
submit (`webshop/utils/follow_ups.py`, hooks on Sales Order and Sales Invoice).
The cron job at 08:15 sends what is due, logs each mail on the entry and as a
**Communication on the Customer** (the customer's timeline is the audit), then
schedules the next step. Stop rules: cancel, return, unsubscribe (Frappe's own
Email Unsubscribe scoped to the Customer, linked from every mail), "ordered
again", and a step missed by more than two weeks is skipped rather than sent
late. A step can follow the item's `replenishment_days` (80% of the cycle).

Webshop Settings (Emails tab) holds the master switch `enable_purchase_follow_ups`
(off by default: nothing is enrolled, nothing goes out) and `follow_up_audience`
(shop customers only, or every customer — each flow then keeps its own
`only_website_orders`). The tab shows the figures (`get_email_stats`).

`webshop/utils/abandoned_carts.py` runs hourly on the open shopping-cart
Quotations of signed-in customers (Webshop Settings, Emails tab: delays,
template, from which email a single-use coupon is generated). The email links
land on `/cart?add=ITEM&qty=1` and `/cart?coupon=CODE`
(`templates/pages/cart.py`), and the review email on `/route#write-review`.

> `seed_follow_up_email_templates` ships the templates and two flows switched
> **off**: a client instance must never start mailing because it migrated.

> **A reminder links the cart, and Frappe refuses to delete a linked document.**
> `update_cart` deletes the quotation when its last line goes; a customer who
> had received a reminder therefore got a 417 on the cross of their last line
> and could never empty the cart (osiris, 2026-09-07). The `LinkExistsError`
> branch now releases the reminders too (`_release_abandoned_cart_reminders`),
> next to the unsuccessful payment requests it already released.

> `frappe.db.has_column("Webshop Settings", ...)` raises TableMissingError: a
> Single has no table — ask `frappe.get_meta(...).has_field()`.

> A GET is never committed by Frappe, and `frappe.Redirect` ends the request:
> `/cart?add=` commits explicitly before redirecting. `frappe.sendmail` commits
> on its own, which discards any savepoint around it.
