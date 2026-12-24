---
paths:
  - "webshop/webshop/auth/**"
  - "webshop/public/js/auth_dialog.js"
  - "webshop/webshop/shopping_cart/{guest_cart,utils}.py"
  - "webshop/webshop/utils/{account_menu,portal,portal_rows,address}.py"
  - "webshop/www/my_addresses.{py,html,js}"
  - "webshop/webshop/tests/test_{account_menu,account_pages,account_look,portal_address_book}.py"
---
<!-- //// Neoffice — added file (no upstream equivalent): who gets an account, when it is confirmed, and the three identities to test with. -->

### Guest Session Handling

Guest users are identified by a guest session ID stored in cookies:
- Guest cart linked to quotation with `guest_session_id` field
- On login, guest cart can be merged with user cart
- Session management in `webshop.webshop.shopping_cart.guest_cart`

### An account opened at once (decision D-9, #691)

`webshop/webshop/auth/confirmation.py`. A shopper who creates an account in the sign-in dialog is
**signed in at once** and can order. The welcome email's link then confirms the address and sets
the password. Before, the account stayed shut until that link was clicked: the checkout's forced
dialog came back, and an agent buying for somebody never got past it. Webshop Settings'
`open_account_at_once` (on by default, `patches/add_email_confirmation_field`) is the switch.
Until the link is clicked, the User carries `email_confirmation_pending`.

- **Only an address the shop does not know is opened at once.** `get_party()` attaches a new
  account to the Customer whose Contact carries its address, with that customer's addresses,
  orders and invoices. Opening such an address without proof would hand a stranger somebody's
  account, so it keeps the link first (a `Contact Email` row decides). A site for business
  accounts only keeps it first too.
- **The first way back in confirms the address.** The account has no password, so only the
  mailbox leads back in: the welcome link (`update_password` with its key), a sign-in link, a
  social login. The `on_login` hook clears the flag and closes every other session of the account,
  so whoever opened it without owning the address loses the session they kept. It runs before
  the new session exists, while `frappe.session` is the requester's. Staff signing in as the
  customer prove nothing: the desk's impersonation comes with the staff's own session, and
  **`bench browse --user` signs in from outside any HTTP request**, after `LoginManager()` resumed
  a Guest session of its own — it read exactly like a visitor back from the mailbox and
  confirmed a test account on osiris (2026-09-26). Only a sign-in with `frappe.local.http_request`
  (set by frappe's app for a real request) counts.
- **An order paid on account waits for the confirmation** (2026-09-26). Paying on account ships
  before the money is in, so an unconfirmed account's order is placed **On Hold** and marked
  (`Sales Order.awaiting_email_confirmation`, `patches/add_email_confirmation_hold_field`). The
  confirmation's `on_login` queues `release_held_orders`, which resumes each order as the desk's
  Resume button does (`update_status("Draft")`, credit limit included) as Administrator, with a
  timeline note naming the customer's confirmation. An order the credit limit refuses is rolled
  back to its savepoint, stays held, and its timeline says why. The mark lives only while the
  order is On Hold (`on_sales_order_change`, Sales Order `on_change`): an order the merchant
  resumed and held again for a reason of their own is never released by the customer. The tile,
  the thank-you page and the order's timeline say the order waits (the desk's simple view does
  not show the mark). A site that has not migrated yet cannot mark the
  order and does not offer the method to an unconfirmed account (`can_hold_orders`), as before.
  Card and transfer-before-shipping are unaffected. (Until 2026-09-26 the method was simply not
  offered to an unconfirmed account.)
- **Website Settings' "Disable Signup" is honoured** (2026-09-26, `api.signups_disabled`): frappe's
  own `sign_up()` refused, and `create_account` opened accounts whatever it said. No instance had
  it ticked the day it changed (read-only census), so nothing changed where it is not. **Frappe
  ticks it on a site created from scratch** — the field's default is 1, written the first time
  the Single is saved — and the CI's site is one: the account tests pin `signups_disabled` to
  False, and a new shop instance must have it unticked to take sign-ups.
- `create_account` creates at most 20 accounts an hour per address (`SIGN_UPS_PER_HOUR`, a
  counter of the accounts actually created: frappe's `rate_limit` counted every call, and the
  browser suite's refusals used the allowance up in an afternoon) and honours frappe's
  `max_signups_allowed_per_hour`. It no longer returns the exception's text to the
  visitor. The dialog reloads the page signed in and shows the server's notice after the
  reload (`sessionStorage`), because a website page resolves no new `__()` string.

### Testing with a non-desk account

After any upstream merge, permission change or routing change, test with **three
identities**, not one — Administrator passes everything by construction:

1. **Anonymous** (logged out)
2. **Website User** (portal customer, no desk role) — the one everybody forgets
3. **Admin / staff**

For the Website User, probe the API from *their* session, not just the UI:
anything other than a `403` on private data is a leak. `01-authentication.spec.js`
does this for the anonymous case, and it is why the catalogue helpers read the
shop pages instead of `frappe.client.get_list` — which correctly refuses them.
