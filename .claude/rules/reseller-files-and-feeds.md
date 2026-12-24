---
paths:
  - "webshop/webshop/catalogue/{rows,tables,feed,feed_api,share,catalogue_api,jobs}.py"
  - "webshop/webshop/catalogue/test_{rows,tables,files,feed,share}.py"
  - "webshop/webshop/doctype/reseller_{feed,catalogue}/**"
  - "webshop/www/my-catalogues/**"
---
<!-- //// Neoffice — added file (no upstream equivalent): the CSV, JSON, workbook, Shopify and Google files, the feed and the shared link. -->

# The reseller's files, feeds and shared links

The brand, the sheet and the PDF: `.claude/rules/reseller-catalogue.md`.

- **Files and a feed** (lot 3, 2026-10-31): the same selection, job and page, three more outputs. `rows.py` makes
  the lines — one per thing that can be bought, so a model is its variants — and `tables.py` writes them as CSV and
  JSON (the machine names of `rows.columns_for`, English, the same whatever the language) or as an Excel workbook
  (translated headers, figures that stay numbers). A workbook or a CSV is a `Reseller Catalogue` with a `format`,
  asked on the same page (`create_catalogue(format=…)`), made by `jobs.generate`, listed, downloaded and kept like a
  PDF; it needs no Chromium, and no brand when it carries no selling price. The price mode is the server's decision:
  `customers` (what they pay plus their markup), `tariff` (what they pay, for themselves), `both`, `none` — **a PDF
  and a feed refuse `tariff` and `both`**, the PDF because it is for their customers, the feed because its address is
  a secret that can leak. The shop's own price is in no line. Limits: 5000 lines (`rows.MAX_ROWS`), counted in
  lines at the request, so the page says "too many" before the job does.
- **The feed** (`feed.py`, `feed_api.py`, doctype `Reseller Feed`, up to three a customer since lot 5h) is a file a script or a shop's
  importer reads at `/feeds/reseller/<token>/products.csv` (or `.json`): the products, with photos as whole public
  addresses, descriptions, EAN, manufacturer's reference, availability and the selling price. It is written by a job
  (`feed.refresh`: when saved, by the button, each night for the feeds read in the last 14 days or made in the last 14;
  twelve saves or refreshes a day, all the customer's feeds together), never while somebody reads. The token is 24 random bytes; the table keeps its
  SHA-256 (to find the feed) and the Password field keeps it encrypted (so the page can show the address again).
  A new address closes the old one at once; an address that leads nowhere, a reseller the shop no longer allows and a
  feed with no file yet are the same 404, and a connection that asks for many wrong ones is slowed (`throttle`).
  `ETag` and `If-None-Match` answer 304; the last read is written to the hour (a GET is never committed by Frappe).
  Measured on osiris, 2026-10-31: the whole catalogue (324 lines) is 10.8 s with prices (33 ms a line: the customer's
  price is the cost, as in the PDF), 0.7 s without; CSV 137 KB, JSON 236 KB, workbook 47 KB, 161 MB at the peak, so
  5000 lines are about 165 s of a job that may run 1500. Read from outside (a plain `urllib` script): 200, `ETag`,
  304 on revalidation, the photo of the feed's address downloads, a wrong or missing token is a 404, the old address
  of a replaced one too.

- **A link and an e-mail** (lot 5d, 2026-10-31, `catalogue/share.py`): a reseller gives a finished catalogue to somebody with no login, in
  two ways, both started by them and never by the shop. **A link** (`/shared-catalogue/<secret>`, `ShareRenderer`, 7, 14 or 30 days, never
  past the catalogue's own life) serves the file as it was made; **an e-mail** to one address carries the link, not the file, in the
  name of the reseller's brand (the shop's outgoing account sends, the brand's contact address is the reply-to).
  - **A file that carries what the reseller pays (`tariff`, `both`) is never shared nor sent**: the address is a secret that gets
    forwarded, and the feed refuses the same modes (`share.sharable`; the serving rule is the sharing rule, so a catalogue whose options
    were changed afterwards is not served either).
  - The secret is 24 random bytes: the table keeps its SHA-256 (`share_hash`, to find the catalogue) and the Password field
    `share_token` (so the page shows the link again); stopping the link deletes both. A wrong, expired, stopped or deleted link, or one
    of an owner the shop no longer offers the catalogue to, is the same 404; many wrong ones from one connection are slowed (429).
  - The e-mail goes to **one address** (`escalation.single_email`: a list, a name or a header in the field is refused), the reseller's
    message is text (escaped, control characters dropped, 500 characters), and the day is bounded: 20 e-mails a reseller, 3 to one
    address (counters in Redis: **a test uses an address of its own**, they outlive a run). A mail server that cannot send is told to
    the reseller without the modal frappe would push (`_queue_mail` gives back the message log).
  - `test_share` is in the blocking list; three mutations were run on the clone (the price they pay shareable, an expired link served,
    the message unescaped): each turned the suite red.

Lot 5g, the Shopify file:

  - **A Shopify import file** (format `SHOPIFY`, prices `customers` or `both`): `tables.shopify_bytes` writes Shopify's own columns (a subset of its
    template) from the same lines as the other files: a model is one product with its variants under it (title = the model's, `model_name`, which no
    other file prints), at most three options (the rest share the third), pictures as rows of their own, the selling price in `Variant Price` and,
    in `both`, what they pay in Shopify's `Cost per item`. A line with no selling price is left out (Shopify refuses a variant without one, and 0 would
    sell it for nothing); stock is not tracked. **Written from the documented template, not tested against a live Shopify import.** A file with their
    cost is never shared (same rule as the others); the download is named `<title>-shopify.csv` (`jobs.download_name`).

Lot 5h, several feeds and the Google file:

  - **Up to three feeds a customer** (`feed.MAX_FEEDS`). **The first is still named after the customer** (its files, its address and every existing
    record keep working; `ResellerFeed.autoname` takes `flags.name_it`); the others get a random name. Every function now takes the feed's name,
    and `feed.own_feed(customer, name)` is the one place that checks a feed is theirs: someone else's name is not told apart from none. `name` empty
    is their first feed; **a name that is not a text is "?" (no feed), never their first** (`feed_api._name`). A feed has a `title` (optional, kept when a
    save sends none, cleared by an empty one). The page's state carries `feeds` (and `feed`, the first, as before) and `max_feeds`; saving the form with a
    feed chosen changes that feed, with "a new feed" makes one. Refresh allowance per customer: 12 a day, all feeds together.
  - **A Google Shopping file** (`products.xml`, RSS 2.0 with the `g:` namespace, `tables.google_bytes`) is the third address of a feed that carries
    prices (`prices: customers`); a feed without prices has none, and its old file is removed at the next refresh. A line with no price or no page address
    is left out (Google refuses both); the page address is the shop's: the reseller's own shop puts its own in its place. Never the price they pay.

### What cost time

> **The feed's files are in the site's private folder, not File records.** File shares the file on disk between
> records with the same content, so the refresh of one reseller would have deleted the file of another whose feed was
> byte for byte the same. Named by a hash of the customer, written beside and moved over (`os.replace`), so a reader
> never sees half a file. A failed refresh leaves the last good file in service.

> **openpyxl refuses a string with a control character** (`IllegalCharacterError`: a vertical tab pasted from a word
> processor in a product's name), and `jobs.generate` turned that into "could not be made" for a workbook that the CSV
> and the feed produced. `tables._sheet_text` strips them from every text of the workbook; the CSV is left as it is.

> **openpyxl turns a string that starts with `=` into a formula.** Every text cell of the workbook is set to a
> string (`cell.data_type = "s"`). The CSV is left as it is on purpose: it is for another system, and an apostrophe
> added to a name would be imported with it.
