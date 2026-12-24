---
paths:
  - "webshop/webshop/catalogue/{access,api,book,book_pdf,brand,catalogue_api,images,jobs,languages,logo}.py"
  - "webshop/webshop/catalogue/{markup,markup_rules,pdf,qr,refusals,selection,sheet,sheet_api,sheet_links}.py"
  - "webshop/webshop/catalogue/test_*.py"
  - "webshop/templates/catalogue/**"
  - "webshop/www/{my-brand,my-catalogues}/**"
  - "webshop/webshop/doctype/reseller_{catalogue,catalogue_group,catalogue_profile,markup_rule}/**"
  - "webshop/templates/generators/item/item_sheet_links.html"
---
<!-- //// Neoffice — added file (no upstream equivalent): the reseller's brand, product sheet and PDF catalogue. -->

The files, the feeds and the shared links: `.claude/rules/reseller-files-and-feeds.md`.

### The reseller catalogue and the product sheet (`webshop/webshop/catalogue/`, 2026-10-30)

Off by default (Webshop Settings, tab "Reseller Catalogue"; the sheet has its own switch, `enable_product_sheet`).
A customer of an allowed group saves a brand on `/my-brand` (logo, colour, contact lines, markup, rounding, VAT);
`markup.py` prices what they pay plus their markup. Study, plan, measures and pitfalls: the Obsidian folder
`Neoffice/Catalogue-Revendeur/`.

- **The product sheet is a dedicated A4 template** (`templates/catalogue/product_sheet.*`) printed by the shared
  Chromium (`pdf.py`), never a print of the page. `sheet.py` reads `seo.facts.product_facts`, so it cannot say what
  the page, the JSON-LD and the feed do not. Two doors in `sheet_api.py`: `product_sheet` (anybody, throttled per
  connection, kept five minutes) and `my_product_sheet` (`access.require_reseller`, the identity is the session's);
  the reseller's sheet never prints the buying price, the struck price or the supplier's promises.
  - **The page offers them as one quiet row, not two buttons** (2026-11-02, `item_sheet_links.html`, fed by
    `sheet_links.sheet_links` → `[{label, href, own}]`): a small file icon (Lucide `file-text`, `currentColor`) and
    "PDF" for the shop's sheet, the same with a "B2B" tag for the reseller's own. The full labels stay as the tooltip and
    the hidden name a screen reader hears (what is drawn is `aria-hidden` and needs no translation). Ink only
    (`--wsh-muted`, `--wsh-text` on hover), 28 px high (36 on a touch screen). The row ends the buy column, **after the
    trust items**: between the promises and the trust list it stopped `.wsp-promises + .buybox-trust` from matching.
    `test_sheet_links` reads the template, the include's place and the stylesheet (eight mutations turn it red).
- **A picture is read only from the site's public files** (`images.public_file_path`), rebuilt small and embedded as a
  data URI: the engine fetches nothing.
- **The catalogue** (`/my-catalogues`, lot 2) is made by a job, never in a request: `catalogue_api.create_catalogue`
  writes a `Reseller Catalogue` (`Queued`) and queues `jobs.generate` in the long queue; the job prices every product
  as that customer pays it (`customer_pricing`, their list) plus their markup (`book.py`), then renders twice
  (`book_pdf.py`): the first render's bookmarks give the page of each section, which the second puts in the contents
  (placeholders of the same width, so nothing moves). The page polls `get_catalogues`. A model is one card "from" its
  cheapest variant. One catalogue at a time and ten a day per customer, 1500 products and 400 pages, kept 30 days
  (`jobs.purge`, daily). The price the reseller pays is never printed: `test_book` fails when it is (nine tests turned
  red when a mutation printed it). Measured on osiris: 308 products in 14 s of work, 43 pages, 2.6 MB.

- **Markups of their own** (lot 5a, 2026-10-31): a reseller marks a category, a brand or a product up by a percentage
  of its own (`Reseller Markup Rule`, rows of their profile's `markup_rules`, edited on `/my-brand`). The most specific
  rule that names a product decides: the product (a model's rule covers its variants), then its category (the closest
  one above it in the item group tree), then its brand, then the catalogue's own markup (`markup.Markups.percent`, pure;
  `markup_rules.load` reads the rows and the tree). Every output reads it: the PDF catalogue (`book.py`, a model's "from"
  price is marked up as the model is), the files and the feed (`rows.py`), the product sheet and the page's preview;
  what they pay is never changed, and the shop's price is in no line. A rule of 0 % is a rule.
  - **A rule's name is a Data field, not a Link**: Frappe fills a Link to Item Group or Brand with the session's default at
    insert time. `markup_rules.unknown_target` checks it against the shop at save (a category, a brand, a Website Item the
    catalogue could hold), so a rule that names nothing is refused instead of sitting in the profile.
  - **A product rule names a Website Item**, which a variant is not: the page's search finds models and plain products, and a
    variant follows its model's rule. `Markups` still honours a rule on a variant code, for a profile written at the desk.
  - **The feed and the nightly refresh read the profile's rules as they are then**, like the markup of an existing feed.
  - `/my-brand` asks the server with its own `fetch` now (`frappe.call` stays mute on a 429 or a 502).

- **A page of the shop starts a catalogue** (lot 5b, 2026-10-31): a reseller sees a quiet "Make a catalogue" link next to the quick
  order on `/all-products`, a category, a brand and `/occasions` (`listing_context.catalogue_url()`, `window.catalogue_url`,
  `views.js` `update_catalogue_link`; empty for everybody else, so nothing is drawn and nothing says the feature exists). It follows
  the page: its address carries the category, the brands and the search the listing is on (`?group=…&brand=…&q=…`), and
  `/my-catalogues` ticks them (`applyListingLink`: only names the shop offers; the search brings the products it finds, as the
  picker does). **What a catalogue can hold is categories, brands and products: every other filter (price, attribute, stock,
  discount) is not kept**, and the link's hint says so. Both scripts are bundles: `bench build --app webshop` before the link shows.
  `/my-catalogues` also says how many particular markups apply (`particular_markups` of the page's state) and its requests end
  (own `fetch`) like `/my-brand`'s.

- **The language of the texts** (lot 5c, 2026-10-31): a catalogue, a file or a feed carries `options.language` (`languages.py`): the
  name and the short and long descriptions of each product as the shop's visitors read them in that language
  (`localized.translation_rows`, the multilingual project's), the address of each product under that language's prefix, and the
  words around the products (the cover, the contents, the headers of a workbook) in it as far as the shop is translated into it
  (`jobs.speak` sets `frappe.local.lang`; the rest stays English — nothing is promised in German or Italian beyond the product
  texts). Prices, markups and the selection do not depend on it; a product with no visible translation keeps its source text.
  - **The language is checked when it is asked for, against what the site enabled** (`languages.is_offered`, in `catalogue_api._ask`
    and `feed.save`); the job reads the stored option and trusts it, because a job has no request, so `site_languages()` is empty
    there unless the site is pinned (`jobs.pin_site` sets the Website Profile the catalogue was asked on). The page only shows the
    select when the site offers a language.
  - **A job reads the translations as a visitor** (`languages.as_visitor`: `frappe.set_user("Guest")`, never inside a web request). The
    theme shows System Managers and Website Managers the machine translations a site holds back until they are reviewed
    (`can_preview`), and the nightly refresh of a feed runs as Administrator: without it the feed would print what the shop does not
    show yet.
  - **A variant keeps its own page's name**: a model's translation is the model's (the multilingual façade says the same of a cart line).
  - The tests hand `translation_rows` what the theme would answer, so they run on the CI's site, which has no theme.

- **A used unit says so, and the pictures have a quality** (lot 5e, 2026-10-31): a reseller who lists a used or refurbished unit
  must say so, and the shop sells such units as items of their own. Every file now carries a `condition` column (`new`,
  `refurbished`, `second_hand`, from `Website Item.item_condition`; **added at the end of the columns, so nobody's position moves**;
  a variant takes its model's when it has none) and a PDF card of a used unit carries a small "Second-hand" / "Refurbished" tag; a new
  unit says nothing. The workbook words it (`labels["condition"]`). A PDF also has a picture quality (`options.quality`, shown only for
  a PDF): `light` (300 px, for an e-mail), `standard` (440 px, the default and unchanged) and `print` (900 px, quality 88, from the
  picture itself rather than the shop's small copy). The condition is read only where the shop has the custom field.
  - **A fact of the information sheet went missing for a day**: the 5c language line cut "Selling prices" out of the markup branch, so a
    workbook without a language lost it. `test_the_information_sheet_says_whether_the_selling_prices_include_vat_…` holds it now: read a
    block you insert into, not only the one you add.

- **An order form, new arrivals and a Shopify file** (lot 5g, 2026-10-31): the finishing touches the study (note 02) lists for the document and the files.
  - **The order form** (`options.order_form`, a PDF only, a checkbox on `/my-catalogues`; kept only when asked, so a catalogue without it is as before) closes
    the catalogue: the reseller's details to send it back to, blank fields (customer, address, reference, date, signature), then every product with its
    selling price, a **blank quantity** and a blank total. It is a section of the contents like the others (`book_pdf.make_pdf` appends its title, so
    its page number is read from the bookmarks). **Its QR leads to the reseller's own website, never to the supplier's shop**: a catalogue for their
    customers must not name the shop (decision D-2), so the supplier's quick order, which the study had in mind, is not what the QR opens.
  - **A "New arrival" tag** on a card: a product whose Website Item was created within `Webshop Settings.catalogue_new_days` (0, the default, = no tag;
    a bulk import makes every product new for that many days, which is why the shop decides). A used unit never gets it: its own tag says what it is.

  - Tests that count tags or rows must not count the neighbours: `class="r"` is a prefix of `class="ref"`, and a catalogue of a whole group holds
    the model and its variants too, all created the same day.

- **Sheets, covers, several feeds and a Google file** (lot 5h, 2026-10-31): the last finishing touches the study (note 02) lists.
  - **A third layout, `sheet`: one product a page** (grid and list as before). Each section starts a page, each product has its own with a large
    picture (800 px, 95 mm), the long text (`web_long_description`, 1000 characters) and, for a model, a table of its variants with their attributes
    and **their own selling price** (30 at most, the others counted: `book._leaf`). The variants' prices are computed only for this layout
    (`listed`), the grid pays nothing for it. A selection of more than `MAX_PAGES - 6` products is refused at once (`catalogue_api.SHEET_SPARE_PAGES`).
  - **Three covers** (`options.cover`, kept only when not the default): `solid` (a full page in the reseller's colour, the one made until then),
    `band` (a colour band over white) and `minimal` (white with a rule). The title is in ink on the last two, since a light brand colour (yellow) would not
    read on white. Page count and contents are the same whatever the cover.

  - **A `frappe._dict` cannot carry a `values` key** (`row.values` is `dict.values`): a sheet's variant says `cells`. Same trap as `seo/variants.py`.

### What cost time

> **A local variable named after a module hides it.** `_state` called its list of catalogues `rows` and read
> `rows.MAX_ROWS` three lines later: the page's state endpoint answered 500 for every reseller the moment it was
> deployed. The tests that would have caught it were waiting their turn on the clone (twenty suites queued behind
> one lock); the first real page load found it. Name a list for what it holds, not for a module of the same package.

> **A plain read after waiting on a row lock reads the snapshot taken before the wait.** InnoDB's REPEATABLE READ takes
> the snapshot at the transaction's first plain read (`access.customer_of`), so "lock the customer, then check that none
> of their catalogues is running" saw nothing when two requests came together: two catalogues, two refreshes. The
> guards read FOR UPDATE (`jobs.is_running(lock=True)`, `asked_since(lock=True)`, `feed.get_feed(lock=True)`);
> `frappe.get_all` takes no `for_update` in this Frappe (a plain query that ends in `for update` does). The day's cap
> is a Redis counter besides the rows, since deleting a catalogue gave its place back; and a refresh that finds its feed
> stopped (`_stopped`, after a `commit`, which is what lets the next read see the deletion) writes nothing.

> **`fmt_money` drops the currency when Global Defaults hides the symbol** (osiris does): a sheet read away from the
> site printed `160.65` for a price in CHF. `price_text` puts the currency back. The first diagnosis ("the offer has
> no currency") was wrong, and its test stayed green on the old code: see a test fail before trusting it.

> **`frappe.get_site_path("public")` answers `./site/public`**, relative to the sites folder: compared with a
> normalised path, every photo was refused. Normalise both sides.

> **A Data field comes back HTML-escaped from the database** (`Salt &amp; Pepper`), and a template that escapes again
> prints `&amp;amp;`: decode once (`_plain`) before the text enters the sheet.

> **`frappe.parse_json` raises on text that is not JSON**, so a crafted `picked="not json"` was a server error, not a
> refusal (caught by `test_catalogue_api`). A body the browser sends is parsed with `json.loads` inside a `try`.

> **`_("From")` is "De" on this site**, which reads wrongly before a price: a word another app already translates
> needs a context of its own (`_("From", context=…)`; the second positional argument of `_()` is the language).
