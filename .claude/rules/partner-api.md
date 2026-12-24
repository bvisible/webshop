---
paths:
  - "webshop/webshop/partner_api/**"
  - "webshop/www/my-integration/**"
  - "webshop/webshop/doctype/partner_api_{access,order,warehouse}/**"
---
<!-- //// Neoffice — added file (no upstream equivalent): the five calls of /partner/v1, their key, their prices and their stock. -->

# The partner API

Where Commera is awake and its "Partner API" box is ticked, Commera answers `/partner/v1` (`commera_serves_it` in
`partner_api/renderer.py`, 2026-12-22): one address, one door.

- **The partner API** (lot 4, `partner_api/`, 2026-10-31): a reseller asks for it on `/my-integration`, staff allow
  it on the desk (**Partner API Access**: Approve with the scopes — orders, submit at once, calls a minute — Refuse,
  Suspend, Resume), the reseller makes a key there. Five calls under `/partner/v1/` (a page renderer, not a
  whitelisted method: the address is the contract's, and Frappe's own authentication would answer 401 to anything it
  does not know): `GET products` and `products/<code>`, `GET orders`, `orders/<id>`, `POST orders`; the contract is
  `partner_api/openapi.yaml`, served at `/partner/v1/openapi.yaml`.
  - **The key is its own** (`wsk_<id>.<secret>`, header `X-API-Key`, never `Authorization`): the record holds the id and
    the SHA-256 of the secret, shown once on the page. It opens `/partner/v1/` and nothing else, so a leaked key reads
    a catalogue and places draft orders; a Frappe API key on the portal user would have reached everything that user
    may call. Every refusal of a key is one 401 with one message. An unknown id or a wrong secret always says
    `invalid_key`; only whoever holds the real secret reads why it stopped (`access_suspended`, `access_closed`).
    Suspending, revoking, replacing it or taking the group away cuts it at once and touches nothing else of the
    customer; resuming gives the same key back (suspending keeps it).
  - **The price is the caller's own**: `products/<code>` gives `price` on THIS customer's list (what they pay,
    `customer_pricing`, the same figure as the cart), never the shop's, never a selling price. A line of an order is
    `{item_code, qty}`: a `rate`, a `price` or any other key is a 422, not ignored. The order is a draft unless staff
    allowed submission; `idempotency_key` names it (`Partner API Order`, one row a customer and key), so a replayed
    call returns the order, and the same key with other lines is a 422; `dry_run` prices without making anything.
  - **Stock is a quantity, counted where staff chose** (2026-10-31, Jérémy's decision; it was words only): each product tells
    `availability` and `stock`. `Partner API Access.stock_warehouses` (a table of `Partner API Warehouse`, edited on the form)
    names the warehouses: none = the quantity the shop promises its visitors (`seo.availability.bulk_availability`, null for a
    service or a product on backorder); some = the stock they hold, orders deducted (`get_web_items_qty_in_stock`, a group
    warehouse counts its children), in `partner_api/quantity.py`. An order is checked against the same quantity, a refusal
    says what is `available`, and with ONE chosen warehouse (not a group) the order's lines leave from it.
  - **The integration has a switch of its own** (`Webshop Settings.enable_partner_api`, off by default), beside the catalogue's.
    The list of customer groups is shared (`catalogue.access.allowed_groups(settings, switch)`), each thing it opens reads its
    own switch: the Integration page, its menu entry and every key (`authenticate`: 401 `access_closed`) follow
    `INTEGRATION`, the catalogue pages and files follow `CATALOGUE`. An instance can offer one without the other; switching the
    integration off stops every key at once and switching it on gives the same keys back.
  - **The models are not listed**, their variants are (even where the shop hides variants from its listings:
    `selection.product_rows(variants=True)`).

> **ERPNext refuses a second order of a customer with the same purchase order reference** (`po_no`), so `reference` is
> one an order, and an API client that sends a constant one gets `order_refused` from the second order on. The
> contract says so.

> **Frappe's `validate_auth` runs before every route**, renderers included: a two-part `Authorization` header it does
> not recognise (`Bearer x`, `token a:b`) is a 401 from Frappe itself, before any renderer or hook of ours.

> **The integration page asks the server with its own `fetch`, never `frappe.call`.** Same lesson as the assistant's
> bubble: on a 429 or a 502 `frappe.call` never calls its error callback, so "Make a key" pressed during a busy
> moment stayed mute (seen on osiris, 2026-10-31: a 502 on the POST and a button that did nothing). `index.js`'s `call()`
> always ends, and `test_integration_page` runs the real file under Node with a `frappe.call` that never answers and a
> `fetch` that says 502 or 429 (it fails on the old script with an empty message). The 429 was real: the nginx limit
> counted a `POST /`, where every page's `frappe.call` posts, until neoffice-maintenance#2055 stopped it.

> **A YAML plain scalar cannot hold `: `, and a flow mapping cannot hold a comma** in one: `description: A page of
> products (no price: ask…)` and `{…, description: A part of the name, the code}` both broke the contract's file, which
> only a test that loads it with PyYAML can see.
