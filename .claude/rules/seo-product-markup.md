---
paths:
  - "webshop/webshop/seo/{facts,jsonld,variants,availability,site,text}.py"
  - "webshop/webshop/seo/test_{seo,structured_data,variants}.py"
  - "webshop/templates/generators/item/item.html"
  - "webshop/templates/includes/{breadcrumbs,product_card}.html"
  - "webshop/webshop/product_data_engine/references.py"
  - "webshop/webshop/variant_selector/utils.py"
---
<!-- //// Neoffice — added file (no upstream equivalent): what the product page declares: JSON-LD, variants, availability, codes, identity. -->

### What search engines, feeds and AI crawlers read (`webshop/webshop/seo/`)

One package says what the shop tells the outside world, so a page, its structured data
and (lot 3) a Merchant Center feed can never say two different things about a product.
The study, the rules and the plan live in Obsidian (`Neoffice/SEO-GEO-Shopping/`), the
defects in neoffice-maintenance#691.

- **One JSON-LD graph per page, no microdata anywhere.** The product page carried a second
  Product in microdata, named "Code article:", holding the names and prices of the recommended
  products; the tiles' `itemprop`s attached to the page's product. `seo/test_seo.py` fails on
  any `itemscope`/`itemprop` in the templates or `views.js`. The breadcrumb's JSON-LD is
  printed by `includes/breadcrumbs.html` itself, from the trail it shows.
- **The product graph is built in Python from what the page computed** (`seo/facts.py` →
  `seo/jsonld.py` → `context.product_jsonld`, printed once by `item.html`): the price the buy
  column prints (× `conversion_factor`), the struck price only when `formatted_mrp` is printed,
  a sale's dates in ISO 8601 with the site's offset, the gallery's pictures, one GTIN of the
  item's own unit (`product_gtin`: a barcode row typed EAN/UPC first; its check digit right; never
  a number GS1 keeps off the market — prefix 2, 02, 04, 05, 98, 99, an RCN-8 — which Google
  refuses), a `sku` without whitespace, the reviews
  block's rating and reviews, the characteristics, the videos Google can describe. The feed
  (lot 3) reads the same facts. A failure is logged and costs the markup, never the page.
- **Declare only what the page shows.** A gift card's page shows amounts to choose: no offer.
  A model's page shows the variant selector, and declares a `ProductGroup` (next point).
- **A model and its variants are one page, one `ProductGroup`** (`seo/variants.py`, decision D-1,
  2026-09-25).
  - The model's page is canonical, and each variant is a `Product` whose offer names
    `model?variant=<code>`.
  - On that address the server prints the variant's name, price, stock, button code and picture,
    and the selector selects it. The markup stays the same whichever variant is chosen.
  - A variant's own page stays online, because carts and emails link it. It names the model's
    page as canonical, carries the same group, and leaves the sitemap.
  - **Every tile of such a variant links `model?variant=<code>`** (2026-09-26,
    `variants.link_variants_to_models`): the listing's cards (`attach_cards`), the carousels
    (`render_product_carousel`), the product page's recommendations and "bought together", the
    wishlist and the search dropdown. They linked the variant's own page, which points elsewhere.
    IndexNow hears of the model's page, never of such a variant's (`indexnow.grouped_variants`).
  - The feed links `model?variant=` with `canonical_link`.
  - One reading of the variants feeds the selector (`get_all_variants_info`, now
    `variants.selector_data`), the group and the feed. Before, the selector priced every variant
    on the shop's list for everyone: prices hidden from visitors leaked there, and a customer
    with a list of their own read one price and paid another.
  - The prices come from `product_info.variant_prices`, the cached computation the model's
    "from" price uses. Availability comes from `availability.bulk_availability`, the single rule
    in fewer queries. It finds a variant's warehouse in its model; the CI's parity test caught a
    copy that did not.
  - With `enable_variants` off, nothing changes.
  - A `frappe._dict` row cannot carry a `values` key: `row.values` is `dict.values`. The attribute
    values are `choices`.
- **Availability comes from `seo/availability.py`, never from `product_info.in_stock`**, which
  `get_product_info_for_website` only fills when the shop DISPLAYS its stock: a shop hiding it
  told Google everything was out of stock. A shop that takes orders beyond its stock is
  `BackOrder`.
- **The product's codes** (2026-09-26, plan note 20):
  - **GTIN.** `facts.product_gtin` keeps one per product: a barcode row typed EAN/UPC first, and
    never a number GS1 keeps off the market (prefix 2, 02, 04, 05, 98, 99, an RCN-8), which
    Google refuses.
  - **MPN.** The manufacturer's part number comes from `Item.default_manufacturer_part_no`, else
    from the first `Item Manufacturer` row that has one (`manufacturer_part_numbers`): ERPNext
    copies it to the Item only from the row ticked as default.
  - **Shown on the page.** The EAN and the MPN close the characteristics (`shown_identifiers`,
    Webshop Settings `show_product_identifiers`, on by default). A search for a code only finds a
    page whose text says it; the feed and the JSON-LD send them whatever the switch says. A model's
    page prints the chosen variant's, and `item_configure_grid.js` follows the choice from
    `selector_data`'s `codes`.
  - **Search by reference.** A barcode, an MPN or a supplier's reference typed whole finds its
    product, in the catalogue's search and in the quick order (`product_data_engine/references.py`;
    supplier references only with `search_supplier_references`, on by default).
  - **A supplier's reference is never shown or sent.** It would name the shop's supplier, and
    Google reserves `mpn` for the manufacturer's number.
- **The site's identity is the chrome's, declared once on the home page.** builder's
  `site_graph.py` prints the `WebSite` and the `Organization` there and calls the
  `site_organization` hook: `jsonld.site_organization` makes it an `OnlineStore` (legal name,
  a Swiss UID as `vatID`), declares the return window and the free delivery the product page
  promises (`site_policies`, only in the company's country), and returns the physical store as
  a `Store` node (the Store tab's address, hours and closures). Every offer points at those
  policies by `@id`, only when the home page declares them. `seo/site.py::shop_name()` asks the
  chrome for the site's name first (builder's `display_name`), so og:site_name, the title
  suffix and the seller say what the home page says, per site.
- **The site's icon is builder's too** (`site_icon.py`): the icon somebody chose, else a PNG
  drawn from the chrome's mark or the site's initial, served at `/site-icon.png?v=<key>` and
  `/favicon.ico`; every website page names it, the desk keeps its own.
