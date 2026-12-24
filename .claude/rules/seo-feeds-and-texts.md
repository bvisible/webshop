---
paths:
  - "webshop/webshop/seo/feeds/**"
  - "webshop/webshop/seo/{indexnow,page_meta,suggestions,alt_text}.py"
  - "webshop/webshop/seo/test_{indexnow,page_meta,suggestions,alt_text}.py"
  - "webshop/webshop/report/catalogue_ready_for_google/**"
  - "webshop/public/js/override/seo_preview.js"
---
<!-- //// Neoffice — added file (no upstream equivalent): the Merchant Center feed, IndexNow, the merchant's titles, the picture descriptions. -->

# Feeds, notifications to engines, titles and picture descriptions

- **The Google Merchant Center feed** (lot 3, `seo/feeds/google.py`): one RSS file per site,
  written by a nightly job and by the button of the settings' Google Shopping tab, served at
  `/feeds/google.xml?token=…` (404 without the switch, the token and a file). It reads the page's
  facts, priced as a visitor with no account (`serving()`), because Google compares the feed with
  the page and refuses an item over a cent. A model's variants are the items, tied by
  `item_group_id`; gift cards, services, excluded items and groups are left out and counted in
  the report. A site that hides its prices or sells only to businesses has no feed.

- **IndexNow** (`seo/indexnow.py`, lot 4): Bing, Yandex, Seznam, Naver, Yep and a few others hear
  of a product page that changed — a Website Item saved while published, withdrawn, renamed (the
  old address too), a selling Item Price saved or deleted — through a Redis set drained every ten
  minutes (cron), one request per site open to search engines; a business-only site is left out,
  as robots.txt closes it. The key is served at each site's root (`KeyRenderer`, `/<key>.txt`) and
  drawn when the switch is ticked (Webshop Settings, Advanced tab). **Off by default**: an instance
  never starts calling a third party because it migrated. Google does not take part. A page whose
  product ran out or came back is sent too (`on_stock_ledger_entry`, `queue_availability_flips`).

- **A background job starts in English**, whatever the site speaks: `background_jobs.py` sets no
  language. Text a job writes for a person goes through `frappe.set_user_lang(user)` first, and
  `frappe.local.lang` is given back in a `finally` (`seo/feeds/google.py::generate_feeds`: the
  feed's report came back in English on a French site).
- **`frappe.set_user()` inside a web request spoils the session of whoever made it.** It sets
  `session.sid` to the user's name and empties `session.data` on the live object, which the
  request writes back to the cache when it ends. The feed's button therefore queues a job
  (`generate_now` → `generate_feeds(notify=user)`, which sends the report over realtime), and
  `serving()` raises where `frappe.local.session_obj` exists — only an HTTP request has one.

- **The merchant's own title and description** (lot 6): Website Item, Item Group and Brand carry
  `seo_title` and `seo_description`, the "Search engines" fields.
  - `public/js/override/seo_preview.js` draws their preview of the Google result.
  - `seo/page_meta.py` is the one place a product's, a category's and a brand's title, tab title
    and description are computed. The page prints it, the preview reads it (`seo_preview`), and
    what the merchant wrote wins.
  - Frappe's Website Route Meta (the upstream "Set Meta Tags" button) still applies last.
  - **Nora proposes, the merchant decides** (`seo/suggestions.py`). The model gets the page's facts
    only: name, brand, group, text, characteristics, and a few product names for a category or a
    brand. Without the product names it guessed that "Salles" sold room equipment; they are rooms
    to rent. The form fills the fields only when asked, and the document then records
    `seo_ai_assisted` and its date.
- **What the pictures show, for those who cannot see them** (`seo/alt_text.py`, decision D-11,
  2026-09-25). The merchant presses "Describe the pictures with Nora" on a Website Item. A
  background job asks builder's `describe_image` (Nora Vision first) for one sentence per picture,
  and each proposal reaches the form's dialog as it comes (realtime). The first call wakes the
  model up (~20 s), the next take 1 to 3 s. The merchant corrects and keeps.
  - What is kept goes to `website_image_alt` (140 characters, cut at a word) and to each slide's
    `image_alt` (a custom field of Website Slideshow Item). The gallery reads `image_alt` before
    the slide's heading, which is a caption. `alt_ai_assisted` records the AI assistance, never
    the model.
  - The pictures are read from the item on the server, never from an address the browser sends:
    `describe_image` reads private files and fetches any URL it is given. A site without builder,
    or without a model that sees images, hides the button (`available`) or says so once
    (`no_vision_model` stops the batch).
  - Measured on osiris: five photos of a demo shoe, described in French in 34 s.
- **What Google gets, product by product** (lot 6): the prepared report `Catalogue Ready for
  Google` runs the feed's own rules (`item_entry`, as a visitor of each site) and says, for every
  published product, whether it is sent, why not, and what would make its listing better
  (`entry_warnings`: GTIN or MPN, brand, description, pictures, Google category).
  - It runs as a background job: `serving()` switches the user, which a web request must never do,
    and `execute()` refuses to run inside one.
  - Website Item's *View → Google Shopping* opens it on that product. The workspace's "Search
    engines and AI" card links it with the AI visits report.
