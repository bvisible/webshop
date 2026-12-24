---
paths:
  - "webshop/webshop/shopping_cart/{gift_card_payment,gift_card_sale,cart}.py"
  - "webshop/templates/pages/gift_cards.{py,html}"
  - "webshop/webshop/utils/import_gift_cards.py"
  - "webshop/webshop/tests/test_*gift_card*.py"
  - "webshop/public/js/coupon_code.js"
  - "webshop/patches/*gift_card*.py"
---
<!-- //// Neoffice — added file (no upstream equivalent): the two families of gift cards, and how each one pays an order. -->

### Gift cards, seen from the shop

The product `is_gift_card` shows amounts as chips (`.wsp-gift__chip`, Webshop
Settings' `gift_card_amounts`, a custom amount when allowed); no unit line, no stock
line, no delivery or return promise under it. The line reaches the cart with a
pre-generated code in `gift_card_data`; the paid invoice (`create_gift_cards_from_invoice`)
mints a `Coupon Code` of type Gift Card for the customer, valid `number_of_valid_months`,
and sends `gift_card_notification`; the customer finds it on `/gift-cards` (linked from
the account menu — `standard_portal_menu_items`, which `bench migrate` does **not** sync:
`patches/add_gift_cards_portal_menu` runs Portal Settings' `sync_menu` for existing
sites — and from the cart's quiet links) and
redeems it through the coupon field: the discount is the card's balance, and
`spend_gift_card` (`shopping_cart/cart.py`) takes what the order really spent off the card, once and in place: its code
stays, and `give_gift_card_back` puts it back when the order is cancelled. A gift-card line carries no stock source and no
delivery estimate (`decorate_cart_line` skips it).

> **TWO families of gift card live on one instance, and both are spendable on both
> sides.** The till issues `coupon_type = "Promotional"` with `pos_next_gift_card = 1`;
> the shop issues `coupon_type = "Gift Card"`. Reading the type alone sent a till card
> down the promotional branch — its discount came from its Pricing Rule and its BALANCE
> was never decremented, and those cards carry `maximum_use = 0`, so nothing capped
> them either: a 15.- card granted its 15.- on a completed order and was accepted again
> on the next cart (measured 2026-09-22; POSNext had the mirror defect on ours, #646).
> `is_gift_card_coupon()` reads both, a card with no balance is refused, and a till card
> is **settled in place** — its balance goes down on itself and it keeps the code
> printed on the customer's card, which is how the till settles it. The shop's own
> cards are settled the same way since neoffice-maintenance#2296. The rule is POSNext's, COPIED: webshop must hold without that app.

> **`card.save()` did not persist the balance; `frappe.db.set_value` does.** A 15.- card
> settled for 10.- came back with 15.- on it. A settlement that silently does nothing is
> the defect it was written to close, so the balance is written directly.

> **A gift card's document is named after a human label, not after its code**
> ("Carte cadeau CHF 100.00 - <someone> - YMI2-RYUC-DGM3" for the code
> `YMI2-RYUC-DGM3`). Every `coupon_code` field is a **Link**, so it carries the document
> NAME: webshop writes names everywhere (`coupon_list[0].name`, `gift_card_coupon`) and
> is safe, but anything that sends what a human typed dies on `LinkValidationError` —
> which is what happened at the till (2026-09-22). Renaming the existing documents would
> be worse than the disease; the rule is simply that **a code is resolved to a name
> before it touches a Link**, and that a new card should be named after its own code.

> Two merchant decisions the code does not make: VAT on the sale of the card (the item's
> tax template applies; a multi-purpose voucher is normally taxed at redemption) and
> loyalty points earned on buying one.

> **A card sold WITHOUT VAT pays an order as a PAYMENT, not as a discount**
> (`shopping_cart/gift_card_payment.py`, maintenance#2639; measured on osiris 2026-11-13).
> As a discount it took the VAT off the order a second time (a 40.- card on a 108.10 cart
> left 5.10 of VAT instead of 8.10) and never cleared the debt account its sale had
> credited. How a card was sold is POS Next's `pos_next_origin` / `pos_next_sale_account`
> on Coupon Code (COPIED here, as the rule above: a site without them keeps the
> discount); `create_gift_cards_from_invoice` sets them on a new card from the sale line.
> For a payment the CART still shows the card as a discount (what the buyer pays), the
> ORDER is made at its full price with `gift_card_paid_with` / `gift_card_paid_amount` /
> `gift_card_journal`, and once it is submitted a journal entry books the card's part:
> debit the sale account, credit the customer, the order as its reference (an advance).
> `before_validate` of a Sales Invoice pulls it into an invoice made from the order,
> because ERPNext does not when an invoice is made from an order (measured). Cancelling the
> journal, alone or through its order, gives the card its balance back
> (`give_the_card_back`); `gift_card_journal` is a Data field on purpose: a Link would
> forbid cancelling the journal on its own.
