---
paths:
  - "webshop/webshop/shopping_cart/**"
  - "webshop/controllers/**"
  - "webshop/templates/pages/{cart,checkout,checkout_b2b,order,thank_you}.{py,html}"
  - "webshop/templates/pages/{cart,checkout,order}.js"
  - "webshop/templates/payments/**"
  - "webshop/webshop/utils/payment_methods.py"
  - "webshop/webshop/doctype/webshop_payment_method/**"
  - "webshop/public/js/override/{payment_request,sales_order}.js"
---
<!-- //// Neoffice — added file (no upstream equivalent): the payment methods, the held order, the coupon in the summaries, the checkout's markup. -->

### Payment Processing

Payment flow uses ERPNext's Payment Request system:
- Idempotency tokens prevent duplicate requests (see `payment_handler.py`)
- Payment gateway callbacks handled by `controllers/payment_handler.payment_callback`
- Multiple payment methods configured in Webshop Settings

### Paying without a gateway, and who is offered what

A payment method row (`Webshop Payment Method`, the `payment_methods` table of
Webshop Settings) is **one method offered to one audience, on its own terms**.
`only_customer_group` empty means everyone; filled, it covers that group **and its
sub-groups** — customer groups are a tree. Repeat the same gateway on several rows,
one per group, when each needs its own `payment_terms_template`; when two rows of a
gateway match, the closest group wins (`utils/payment_methods.py`).

`settlement` says how the tile settles:

| value | what happens |
|---|---|
| `Online` | unchanged: the shopper is handed to the gateway, the order follows the payment |
| `Transfer before shipping` | the order is placed and **held**, a Payment Request is raised on it, and **no invoice** is issued until the money arrives |
| `On account` | the order is placed and ships, invoiced on the group's terms |

Both offline paths go through `shopping_cart/offline_payment.py`, never through
`create_payment_request`: there is no PSP to call. The endpoint refuses a method the
customer is not offered — hiding a tile is not a permission — and an idempotency
token stops a double click becoming two orders.

> **A held order cannot be invoiced, so `set_as_paid()` fails on exactly these
> requests.** ERPNext refuses to invoice a Sales Order that is On Hold, and
> `set_as_paid()` raises the invoice — so the framework's own "Set as Paid" answers
> "Sales Order … is On Hold" and books nothing. `offline_payment.settle()` lifts the
> hold first (`update_status("Draft")`, which restores the *computed* status, it does
> not draft the order), then hands over to ERPNext. The desk button lives in
> `public/js/override/payment_request.js`. Measured end to end: payment entry,
> request Paid, order To Deliver, invoice Paid on the row's terms.

> **Never name a Link field `customer_group`.** Frappe fills a Link of that name with
> the session default at insert time (Selling Settings), so "empty means everyone"
> can never happen — the rows come back naming whatever the session defaulted to, and
> on a shop whose default is a real group every method would silently be restricted to
> it. Hence `only_customer_group`, the same name and the same reason as
> `Cross Sell Offer.only_customer_group`.

> **The QR bill was already there.** `Oslo Payment Request` (neoffice_theme) has
> carried the Swiss QR from the start — company header, recipient, order reference,
> amount due, and the order number in the bill's "additional information". What was
> added is the retention sentence (read off the order's state, so it never claims a
> hold that is not happening) and the same bill **on the order itself**, built by the
> payment request's own builder so both documents print an identical bill.

### The coupon in a summary

> **A coupon on the grand total is shown as pre-discount figures plus its own
> line.** ERPNext folds a document-level discount into `net_total`, so a summary
> that prints `net_total` next to the pre-discount tax and the full coupon line
> shows three numbers that do not add up (29.61 + 2.66 − 3.56 displayed as
> 32.00). Every summary — cart page, checkout (server render and
> `checkout.js`), thank-you page, and the Builder cart drawer in the `builder`
> fork — prints `total` minus the taxes included in the price, the tax rows'
> `tax_amount`, then `-discount_amount`. Change one, change them all.

> **The checkout removes the coupon before a shipping rule or a quantity
> change, then puts it back.** The removal predates this work; what changed is
> `restoreCoupon()`, which re-applies through `apply_coupon_code` so validity
> and usage limits are checked again. That endpoint accepts the Coupon Code
> document *name* as well as the code the customer types, because the
> quotation only stores the name. Without this, the coupon from an
> abandoned-cart email vanished at the shipping step.

### The checkout, read by a browsing agent (2026-09-25, #691 lot 4)

AI agents and assistive technology read the page's accessibility tree; the checkout was
audited for them (PRs #17, #18, #21). What must stay true:

- **The information form posts** (`method="post"`): a GET put names, email and address in the
  URL for a visitor, whose page never initialises. A visitor's page is `inert` behind the
  forced sign-in dialog; the sign-in dialog is a `role="dialog"` that makes the page behind it
  inert, and Escape or a click on the backdrop closes it when the sign-in is not forced.
- **Every contact and address field carries its autofill token**, and `required` says exactly
  what the step validates in `checkout.js` — no more, no less (`.shipping-required` for the
  four shipping fields the step checks).
- **The shipping and payment choices are real radios, transparent and laid OVER their control**
  (inline styles in `checkout.js`, the page script has no build step). `hide` took them out of
  the tree; shown with the page's rules they grew each card by 24px; under Bootstrap's
  `z-index: -1` a click on the radio itself — the one an agent finds — chose nothing.
- **Each payment tile keeps its own ids.** Upstream overwrote them with one id per gateway type:
  three Payrexx accounts shared their ids and one tile's terms label ticked another's box.
  `frappe.call` sends `context` as a JSON string, which `get_payment_template` ignores: the ids
  come from the account (`context_ids`), else one per account.
- **A document named over HTTP must be the caller's** (`_refuse_foreign_reference`, #747):
  `get_payment_template` and `get_payment_methods` are open to visitors and `_document_to_pay`
  checks nothing, by design (the booking module checks `_may_pay` and calls them from Python).
  The check runs before each endpoint's `try`, which would log a refusal as an error.
