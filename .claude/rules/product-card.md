---
paths:
  - "webshop/templates/includes/{product_card,product_carousel,wishlist_component}.html"
  - "webshop/webshop/utils/{product_card,product_carousel_helper,carousel_cache}.py"
  - "webshop/public/js/product_ui/{grid,list}.js"
  - "webshop/public/scss/webshop_product_{card,carousel.bundle}.scss"
  - "webshop/webshop/tests/test_product_card.py"
---
<!-- //// Neoffice — added file (no upstream equivalent): the one tile of the catalogue, the carousels and the wishlist. -->

### One product card

`templates/includes/product_card.html` is the only product card, in four variants
(`grid`, `list`, `carousel`, `wishlist`). The listing endpoint
(`api.get_product_filter_data`) renders the tile of every item it returns —
`card_html` and `list_html`, through `utils/product_card.py` — and `grid.js` /
`list.js` only append what they are given; the carousel and the wishlist call the
macro directly. The `wsp-card*` classes are the hooks a theme styles; the legacy
classes (`item-card`, `product-title`, `like-action`, `cart-indicator`,
`btn-add-to-cart-list`, `go-to-cart-grid`, `cart-action-container`, `remove-wish`)
stay on the same elements because the stylesheet and the cart and wishlist
handlers read them — and the add-to-cart handler finds its "go to cart" twin with
`$btn.parent().find()`, so both stay direct children of the card's body.

> **Before this, the card lived in six places and three languages** (JS template
> strings, Jinja, a macro) and every fix was made three times — the second-hand
> badge was the last one. Measured after the change: 0.00 % on the catalogue, the
> item group, the wishlist and the product pages' carousels, 18 browser tests of
> the catalogue and the cart green. Two harmonisations on purpose: the carousel's
> discount badge reads "- 20%" like the catalogue's, and a card without picture
> shows `get_abbr`'s two letters everywhere.

> **Calling a macro from Python**: `frappe.get_template(path).module.product_card(…)`
> returns the rendered Markup; the sandboxed environment exposes `frappe.utils`,
> `frappe.session` and the jinja methods of `hooks.py` to it, but nothing from the
> page's context — pass the settings in. `course_offer_count` is the LMS app's and
> is guarded with `is defined`. The environment does not autoescape: titles and
> categories go through `| e`.

> **The cover-fit styles stay inline on the tile** (`aspect-ratio`, `object-fit`,
> the item's focus point): the Webshop Settings toggle must take effect without a
> `bench build`, and the focus is per item.

### The catalogue tile

`public/scss/webshop_product_card.scss` dresses the one card (`grid` and `carousel`
variants) and is imported by the shop bundle **and** the carousel bundle: no frame,
the picture first (square for an object on white, portrait 4/5 when Webshop Settings'
image fit is Cover, with the item's focus point), badges top left and the wishlist
heart top right over it, a second picture on hover when the item has a slideshow
(`utils/product_card.py::second_pictures`, one query per listing), then brand in small
caps, the name on two lines, the stock, the price, and a quiet button that only shows
under a cursor (`@media (hover: hover)`; always on a phone). Four columns from 1200 px
(`col-6 col-md-4 col-xl-3`), two on a phone; the carousel shows two cards and a half on
a phone so the half says there is more to swipe. The listing query
(`ProductQuery.fields`) carries `brand` and `slideshow` for it; the product page's
recommendations — manual (`get_recommended_items`) and automatic (`RAND()` in the same
item group) — carry `brand` and `item_condition`.

> **The old `.item-card` block of `webshop-web.bundle.scss` and the carousel bundle's
> `.card` rules are gone**, not overridden. What is left in `webshop_cart.scss` about
> `.product-container` is upstream's product page and still dead weight.

> **Stars are painted through `--star-fill`, not `fill`.** Frappe's `#icon-star` symbol
> paints its path with `fill="var(--star-fill)"`, so a `fill` on the `<svg>` never reaches
> it: five hollow stars sat next to "4/5" until `.star-filled` set `--star-fill`. The
> Rating field stores 0..1; a review row that compares it with 1..5 draws nothing.

> **The catalogue tile's picture is centred by the card's own rule, not upstream's.**
> `.item-card-group-section .card-img` keeps a 1rem margin and a 210px cap: the picture
> sat 16px right and down in its box, clipped on two sides. On hover the second picture
> has its own ground and the first one fades: a contained picture leaves bands, and the
> first picture showed through them.
