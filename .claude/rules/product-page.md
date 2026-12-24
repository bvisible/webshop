---
paths:
  - "webshop/templates/generators/item/**"
  - "webshop/webshop/variant_selector/**"
  - "webshop/webshop/utils/{promises,test_promises}.py"
  - "webshop/public/scss/webshop_{product_page,product_gallery,variant_grid}.scss"
  - "webshop/templates/includes/product_page.js"
  - "webshop/webshop/tests/test_product_page.py"
---
<!-- //// Neoffice — added file (no upstream equivalent): the product page's hero, its variant selector and its several sources of stock. -->

### The product page

`templates/generators/item/item.html` composes the page (2026-09-11, the one look the
shop has): a flat hero — the gallery on 60 % of the width, the buy column beside it,
sticky on a wide screen — then full-width sections that exist only when they have
something to show (recommendations, bought together, tabs, free content, reviews,
recently viewed). The gallery (`item_image.html`) follows the number of photos: a
mosaic from three (two large, then the rest, every row filled), a thumbnail rail with
two, one picture otherwise, a swipe strip on a phone; any picture opens the zoom. Its
tiles are portrait when Webshop Settings' image fit is Cover and square otherwise. The
buy column (`item_details.html`) keeps every control the cart, wishlist and
multi-warehouse handlers read (`item_add_to_cart.html` is untouched but for the "MRP"
prefix), adds the shop's **promises** (`item_promises.html`, `utils/promises.py`) and
three folds — description, characteristics, brand — as native `<details>`.

The promises are four fields of Webshop Settings (`free_shipping_from`,
`delivery_delay`, `return_days`, `promise_note`, section "Shopping Promises") which a
Website Profile overrides for its site through custom fields the shop adds to that
doctype (`patches/add_promise_fields_to_website_profile.py`); `get_shopping_cart_settings`
does the shadowing, `shopping_promises()` writes the lines, and an empty set prints
nothing — no block, no heading.

> **Upstream's product-page rules live in `webshop_cart.scss`** (`.product-container
> .item-cart .product-price` and friends, a 22px price, a 13px description, a padded
> 350px picture box). They outrank a lone class, so every rule of the new column is
> rooted on `.wsp-product`, and the gallery neutralises `.product-image` — a class the
> browser tests and the zoom still read — on its own containers. The `@media (max-width:
> var(--md-width))` blocks in that file never applied: a media query cannot read a
> custom property.

> **The variant grid binds its button by class.** `document.querySelector('.btn-add-to-cart')`
> took the first such button of the document; the grid's own is
> `.variant-grid-footer .btn-add-to-cart`, and it now carries the chosen variant's
> `data-item-code`. Two demonstration products live on osiris for the eye
> (`DEMO-TRAIL-01`, five photos, reviews, bought-together, discount; `DEMO-TEE`, 3
> colours × 4 sizes, three sizes sold out) — `hide_variants` is on there so the twelve
> sizes do not flood the listings; the brand facet still counts them.

> **Both hero columns are sticky, and that is what makes the shorter one stay.** A
> sticky box only holds while its grid row runs past it, so under a tall mosaic the buy
> column stays, and under a long buy column the gallery stays — no script measures
> anything. The offset is 84px under a sticky site header (`body:has(.site-header--sticky)`),
> 24px otherwise. "Bought together" draws the carousel's tiles like the
> recommendations; a tile prints a price only when the item has one on the **shop's**
> price list (`Webshop Settings.price_list`) — the listing may price it through the
> customer's list, the helpers here do not.

### The variant selector

`item_configure_grid.html` / `.js` draws one row of chips per attribute, in the
template's order, the values in the attribute's own order (`get_all_variants_info`
returns `attribute_values`; numeric attributes sort numerically). A chip is struck
(`is-unavailable`, still clickable: the footer then says out of stock and hides the
button) when no variant in stock satisfies it given the other rows, and absent
(`is-impossible`) when no variant carries it. An attribute whose variants have their
own picture (a colour) shows picture chips, and the gallery's first picture follows
the choice through `window.wspGallery.showImage(url)` (`null` restores). The footer
(price, stock, add to cart) is the old one, and **its button carries `data-item-code`
only once a variant is chosen**: the browser-test fixture reads "a code on the buy
button" as "a purchasable article", and a code posted empty at load made four
catalogue tests open a template page. `12-variants.spec.js` runs signed out.

### Multi-warehouse on the product page

When a product has several sources, the buy column offers one radio per source with
its stock and its delivery estimate, and **the delivery promise follows the chosen
source** (`data-promise="delay"` in `item_promises.html`, updated by
`mw_sync_delivery_promise`); it falls back to Webshop Settings' text when the source
carries no delay. The settings' "delivered in 2 to 4 days" under a supplier source
saying ~15 days was a contradiction on one screen.
