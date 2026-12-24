<!-- //// Neoffice — added file (no upstream equivalent): the paragraphs of the former guide that hold a fact which is no longer true, as they were written. -->

# Superseded passages

Each passage is as it stood in the former guide. The line above it says what is true today; the rule named there carries the corrected text.

## The Item and its Website Item

> Superseded: the copy lives in Commera since 2026-12-24 (`commera/webshop_catalog/item_sync.py`). Rule `app-wiring`.

- Items automatically sync to Website Items via `crud_events.item.update_website_item`

## The guest's cart

> Superseded: the field is `guest_session_id`. Rule `accounts-and-sign-in`.

- Guest cart linked to quotation with `guest_session` field

## The quick order

> Superseded for its end: neoffice-maintenance#277 is done, the classic cart goes through `shopping_cart/shop_rights.py`. Rule `quick-order`.

> **Upstream ERPNext version-15 checks Item and Account permissions inside the
> quotation's validate** (`get_item_details`, `get_party_account`) — a portal
> customer holds neither, so their own cart cannot be priced or saved on a stock
> site (the CI). The fleet's fork has neither check yet. `add_lines()` prices
> and saves through `_save_on_behalf()` — the shop's rights, the customer's
> `owner`/`modified_by` put back — and neoffice-maintenance#277 tracks what
> `update_cart` must do before the next merge of the fork.

> Superseded for `_raw_price`: it is `raw_price` of `utils/customer_pricing.py`. Rule `quick-order`.

> **Upstream's `get_price` crashes on a priced item with no pricing rule.** It
> sets `mrp` only inside `if pricing_rule:`, then reads it two lines later — so
> on a *stock* ERPNext, any item that has a price and matches no rule (the common
> case) raises `UnboundLocalError`. Our erpnext fork captures `mrp` before that
> block, so nothing shows on the fleet; it only bites the CI. This is a *second*
> upstream gap, separate from the missing `warehouse` keyword (which raises
> `TypeError`) — code that must hold on stock ERPNext has to catch **both**.
> `_price_of` falls back to the plain Item Price rate (`_raw_price`): no rule
> means no discount, so the list rate is exactly what the cart carries. Drop the
> shim once the CI's ERPNext carries the fork's `get_price`.

## IndexNow

> Superseded for its end: stock changes are sent (`queue_availability_flips`). Rule `seo-feeds-and-texts`.

- **IndexNow** (`seo/indexnow.py`, lot 4): Bing, Yandex, Seznam, Naver, Yep and a few others hear
  of a product page that changed — a Website Item saved while published, withdrawn, renamed (the
  old address too), a selling Item Price saved or deleted — through a Redis set drained every ten
  minutes (cron), one request per site open to search engines; a business-only site is left out,
  as robots.txt closes it. The key is served at each site's root (`KeyRenderer`, `/<key>.txt`) and
  drawn when the switch is ticked (Webshop Settings, Advanced tab). **Off by default**: an instance
  never starts calling a third party because it migrated. Google does not take part; stock changes
  are not sent yet.

## The linter of a pull request

> Superseded for the file's name: `linters.yml`. Rule `ci`.

- **A pull request runs a third check, "Frappe Linter"** (`semgroup-rules.yml`, frappe's
  semgrep rules, only on the lines a PR changes). Read it with the other two: it was red on two
  PRs while the tests were green, and it had found the two defects above plus a controller
  method named `after_save`, a hook Frappe never calls. A reviewed finding carries
  `# nosemgrep: <rule id>` with the review written next to it. Replay it locally with
  `uvx semgrep scan --config <frappe/semgrep-rules>/rules --baseline-commit origin/version-15`.

## The second-hand toggle

> Superseded: the toggle lives in `sessionStorage` since 2026-09-14 (`webshop.filter_store`), and the badge is drawn once, in `templates/includes/product_card.html`. Rule `second-hand-units`.

- `/occasions` is `/all-products` with the Condition facet locked
  (`www/occasions`, `product_data_engine/listing_context.py`,
  `window.locked_field_filters`). In the sidebar the used units are a **toggle next to
  the discount one** (`views.js` `get_second_hand_filter_html`, 2026-09-13): the same
  life as "discounted only" — a checkbox, a per-visitor preference in `localStorage`,
  a chip — and one query key, `second_hand`, that the engine resolves to
  `SECOND_HAND_CONDITIONS` in `build_fields_filters`, so both query paths agree. The
  link to `/occasions` that stood at the top of the sidebar is gone. Webshop Settings accepts a **Select** as a
  filter field for this; the facet only renders once a published item is not
  New. Badges: `grid.js`, `list.js`, `product_carousel.html` — three copies,
  plus `bench build`.

## The reseller's feed

> Superseded for its figure: twelve saves or refreshes a day, all feeds together (`feed.REFRESHES_PER_DAY`). Rule `reseller-files-and-feeds`.

- **The feed** (`feed.py`, `feed_api.py`, doctype `Reseller Feed`, up to three a customer since lot 5h) is a file a script or a shop's
  importer reads at `/feeds/reseller/<token>/products.csv` (or `.json`): the products, with photos as whole public
  addresses, descriptions, EAN, manufacturer's reference, availability and the selling price. It is written by a job
  (`feed.refresh`: when saved, by the button, each night for the feeds read in the last 14 days or made in the last 14;
  six saves or refreshes a day), never while somebody reads. The token is 24 random bytes; the table keeps its
  SHA-256 (to find the feed) and the Password field keeps it encrypted (so the page can show the address again).
  A new address closes the old one at once; an address that leads nowhere, a reseller the shop no longer allows and a
  feed with no file yet are the same 404, and a connection that asks for many wrong ones is slowed (`throttle`).
  `ETag` and `If-None-Match` answer 304; the last read is written to the hour (a GET is never committed by Frappe).

## The sitemap index

> Superseded: brands have pages of their own (`/brands/<slug>`) and their list, `sitemap_brands.xml`. Rule `seo-crawl-and-addresses`.

- **`/sitemap.xml` is the index** (pages, products, categories, blog), by a `website_route_rules` entry: frappe, webshop and builder each ship a `www/sitemap.xml` and the last installed won the lookup (builder's list is not limited to the site, #2062). The lists are built in
  `seo/sitemaps.py` with the catalogue's own scope (`product_data_engine/catalogue_scope.py`,
  shared with `/shop-by-category`). No brand URLs until real brand pages exist; no
  `changefreq`/`priority`; `lastmod` only when true. The pages sitemap names the shop's
  listings instead of calling `frappe.website.router.get_pages()`, which dies on any non-UTF-8
  file in any app's `www` folder (macOS `._*` files, osiris 2026-09-24).

## The Python tests

> Superseded: nothing runs on `prod.local` any more, the counts are those of September 2026, and the modules outside the blocking list are the eight of `UNTRIAGED` in `ci.yml`. Rules `python-tests` and `ci`.

```bash
# On a real site (dev or prod), run modules one at a time and skip the fixtures:
bench --site sitename run-tests --skip-test-records --module webshop.webshop.utils.test_discount_query

# The whole app only works on a site that has ERPNext's test records:
bench --site sitename run-tests --app webshop
```

**171 tests over 15 modules, green on `prod.local`** (second-hand 8, cross-sell 10, follow-ups 16 and desk 4, added on 2026-09-03). Three modules are not in
that count — `shopping_cart`, `website_item`, `product_data_engine` — because
they are built on ERPNext's test fixtures (`_Test Company`,
`_Test Price List India`, `_Test Tax 1 - _TC`). Run those on a dedicated test
site; bending them to a real site would make them less faithful, not more useful.

**The informative suite's 23 errors belong to four modules**, measured on 2026-09-16 on the run of
`b5ef1c3f86` (358 tests, 23 errors, 39 skipped): `product_data_engine` 8, `multi_warehouse` 7,
`website_item` 7, `shopping_cart` 1, and nothing else. The first three are the fixture-bound ones
just named; `multi_warehouse` dies on `TypeError: get_price() got an unexpected keyword argument
'warehouse'`, the keyword only the fork carries — so that gap costs seven errors here, not only the
one test that skips itself. None of the four can join `ci.yml`'s blocking list while the CI runs
stock ERPNext. Read that log for what it is: the full-app run prints failures only, so a module
absent from it is not thereby green — it may have been skipped entirely — and a module green in the
full run can still fail alone, without the data an earlier module left behind.

> Superseded: the clone `prodclone.local` holds webshop, a module runs there before the CI. Rule `ci`.

> **`bench run-tests` on `prod.local` is refused by the fleet's bench** (a guard from
> incident #245: a fixture takes the default outgoing mail account). Osiris'
> `subtest.local` has no webshop. A new test module runs in CI only — put it in
> `ci.yml`'s blocking list, or it is never read. Since `efcf65bd61` the workflow checks itself:
> a step compares the `test_*.py` on disk with the modules the workflow names, and fails the
> pipeline on a test file nothing runs, or on a module named for a file that is gone. It caught
> nine unlisted modules the day it landed, one of them three tests that were false as well as
> invisible.

## The browser tests

> Superseded for `premierArticleAchetable`: it is `firstBuyableItem`. Rule `browser-tests`.

> **The suite buys the first product it finds — and a second-hand unit is one
> of a kind.** The newest product in the catalogue was a used unit with one
> piece in stock; the B2B spec ordered it for real, and seven cart tests then
> failed on an item nobody could add twice. `premierArticleAchetable` skips
> second-hand units, and every helper reads the product code from the buy
> button: the Builder cart drawer sits in the header and its lines carry
> `data-item-code` too. After a Playwright upgrade, run
> `npx playwright install chromium` first — otherwise every test is red with
> "Executable doesn't exist", and the shop has nothing to do with it.

> **A fixture that reads the whole page reads the neighbours too.** `premierArticleAchetable`
> rejected any product whose page carried a `.condition-badge`, to skip one-of-a-kind used
> units; once the recommendations carousel badged its used items, every page carried one,
> the fixture answered "no product" and the suite skipped itself green (24 tests, 5
> skipped, none failed). It reads the buy column only now (`.product-condition`,
> `.wsp-buy .condition-badge`). Read the `skipped` count after every change to a tile.

## The title's suffix

> Superseded for its last sentence: `seo/site.py::shop_name()` asks the site chrome first. Rule `page-templates-and-strings`.

> **`context.title` is the heading, not only the tab.** The site chrome prints it
> as the H1 and as the last breadcrumb, so a controller that suffixes it with the
> shop name for SEO ("Fleece | <shop>", reported on a client shop) writes that suffix
> on screen. The product page had the split since July (`context.html_title`, fed to
> `{% block title %}`); the category page got it on 2026-09-11, with
> `tests/test_item_group_page.py`. The suffix itself is Website Settings' `app_name`
> — "Neoffice" on an instance nobody renamed.

## Gift cards

> Superseded: the page is `/gift-cards`, `process_gift_card_split` is gone (neoffice-maintenance#2296), and a card of either family is debited in place. Rule `gift-cards`.

### Gift cards, seen from the shop

The product `is_gift_card` shows amounts as chips (`.wsp-gift__chip`, Webshop
Settings' `gift_card_amounts`, a custom amount when allowed); no unit line, no stock
line, no delivery or return promise under it. The line reaches the cart with a
pre-generated code in `gift_card_data`; the paid invoice (`create_gift_cards_from_invoice`)
mints a `Coupon Code` of type Gift Card for the customer, valid `number_of_valid_months`,
and sends `gift_card_notification`; the customer finds it on `/gift_cards` (linked from
the account menu — `standard_portal_menu_items`, which `bench migrate` does **not** sync:
`patches/add_gift_cards_portal_menu` runs Portal Settings' `sync_menu` for existing
sites — and from the cart's quiet links) and
redeems it through the coupon field: the discount is the card's balance, and
`process_gift_card_split` carries the remainder to a new card on the order. Measured
on osiris on 2026-09-13, end to end. A gift-card line carries no stock source and no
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
> printed on the customer's card, which is how the till settles it. Only the shop's own
> cards are split. The rule is POSNext's, COPIED: webshop must hold without that app.

## The CI

> Superseded: Python 3.12, Mondays at 04:00 UTC instead of every night, about 137 blocking modules, and a red one no longer stops the others. Rule `ci`.

## CI/CD

GitHub Actions workflow (`.github/workflows/ci.yml`) — **green, and it runs**:
- On push to `version-15`, on pull requests, daily at midnight UTC, and on
  demand (`gh workflow run ci.yml --repo bvisible/webshop --ref version-15`)
- Sets up Python 3.10, Node 18, MariaDB 10.6, Redis; installs Frappe, ERPNext,
  Payments and Webshop on a fresh site
- Installs the setup-wizard fixtures, then runs the ten modules that must pass
  everywhere — one at a time, failing on the first red one
- Then runs `bench run-tests --app webshop` as a **non-blocking** step, so the
  state of the whole suite stays visible without making red permanent

> Superseded: history. The push trigger was added, and the workflow runs. `gh` still needs `--repo bvisible/webshop`.

> **It had never run once on this fork.** The workflow listened only to
> `pull_request` and `schedule`; we push straight to `version-15` and GitHub
> does not run scheduled workflows on a fork. On top of that the workflow itself
> was `disabled_manually`. The red runs visible from this repo were upstream's
> (`frappe/webshop`, branch `develop`) — `gh run list` resolves to the upstream
> remote unless you pass `--repo bvisible/webshop`.
