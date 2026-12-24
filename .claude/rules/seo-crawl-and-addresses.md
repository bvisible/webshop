---
paths:
  - "webshop/webshop/seo/{sitemaps,robots,meta,redirects,llms,ai_referrals,language_links}.py"
  - "webshop/www/sitemap*"
  - "webshop/www/brand/**"
  - "webshop/webshop/product_data_engine/{brand_pages,listing_context,catalogue_scope}.py"
  - "webshop/webshop/utils/brand_carousel_helper.py"
  - "webshop/templates/includes/{listing_ssr,sub_categories,brand_carousel,brand_intro}.html"
  - "webshop/webshop/report/visits_from_ai_assistants/**"
---
<!-- //// Neoffice — added file (no upstream equivalent): sitemaps, robots, canonical addresses, redirects, a listing's first page, brand pages, llms.txt. -->

# What crawlers find: addresses, listings, brand pages

- **`/sitemap.xml` is the index** (pages, products, categories, brands, blog), by a `website_route_rules` entry: frappe, webshop and builder each ship a `www/sitemap.xml` and the last installed won the lookup (builder's list is not limited to the site, #2062). The lists are built in
  `seo/sitemaps.py` with the catalogue's own scope (`product_data_engine/catalogue_scope.py`,
  shared with `/shop-by-category`). The brand pages have their list, `sitemap_brands.xml`; no
  `changefreq`/`priority`; `lastmod` only when true. The pages sitemap names the shop's
  listings instead of calling `frappe.website.router.get_pages()`, which dies on any non-UTF-8
  file in any app's `www` folder (macOS `._*` files, osiris 2026-09-24).
- **robots.txt**: `seo/robots.py` fills it when nobody wrote one (the `update_website_context`
  hook in `seo/meta.py`). Paths are anchored (`/cart$`, `/cart?`), or `/cart` would close
  `/cartes-cadeaux`; `/api/` stays open while the category grids load through it.
- **noindex, canonical, descriptions**: `seo/meta.py` — private pages and searched or filtered
  listings are `noindex, follow`; the listings name one canonical; a category without text says
  what it holds. What narrows a listing (search, facets, price range) is one tuple,
  `seo.meta.LISTING_PARAMETERS`, read by robots.txt, the `noindex`, the canonical and the
  server's first page: three copies had drifted, and a listing narrowed by price was neither
  closed nor `noindex`. Generic strings get a translation `context`: `suite` translates "{0} at {1}"
  as a time, and Frappe's merged catalogue lent it to ours.
- **A route change leaves a 301** (`seo/redirects.py`, `doc_events` of Website Item and Item
  Group), written straight into `Website Route Redirect` rows: `WebsiteSettings.save()` would
  validate the whole document and could refuse a product's save for an unrelated setting.
  Frappe's `resolve_redirect` used to extend the hooks list `get_hooks` hands out, which the process keeps
  cached: the database's rows piled up in it for good and an old rule stood in front of a new one (#2063). The fork copies it now.
- **A listing's first page is in its HTML** (lot 2): `server_listing` in
  `product_data_engine/listing_context.py` asks the listing API for the page the script's first
  request finds for a visitor with no preference (locked filters, default stock toggle, default
  sort, `?start=`), and `includes/listing_ssr.html` prints its cards and a pager of real links.
  A searched or filtered listing stays the script's. `views.js` keeps the server's cards on screen
  until its first result replaces them — no skeleton over them, no jump — and its own pager is
  made of links too. Each page of a series is its own canonical. Beyond the last page a `www`
  listing answers 404 through `context.http_status_code`: frappe renders a
  `PageDoesNotExistError` raised during a render at the request's status, 200 (a soft 404,
  `serve.handle_exception`; fixed in the `frappe` fork for the other pages). A category's
  sub-category pills come with the page too (`includes/sub_categories.html`,
  `listing_context.sub_categories`, which the listing API answers with as well), and only
  towards a child group that carries something this site shows: the script inserted them above
  its toolbar once the listing had loaded (70px of drop measured on osiris), and once more after
  every filter change — two rows of the same pills after one click.
- **A brand has a page of its own, `/brands/<slug>`** (`product_data_engine/brand_pages.py`,
  `www/brand`, the route in `hooks.py` `website_route_rules`): the catalogue with the brand locked,
  as `/occasions` locks the condition, under the brand's logo and text, in `sitemap_brands.xml`.
  Only a brand carrying something this site shows has one (the facets' scope); any other address
  under `/brands/` does not exist. Every link to a brand used to open the filtered catalogue,
  which robots.txt closes and which names the plain catalogue as its reference — a search for a
  brand found no page of the shop. The product page and the category page's brand cards link
  the page through `brand_page_routes()` (a jinja method, one query); a brand with no page keeps
  its old link. The slug is ASCII (`Café & Co` → `cafe-co`); two names folding to one slug
  resolve to the first alphabetically.
- **The brand carousel offers only what the site shows** (2026-09-29). Its include takes its
  brands from `brand_carousel_helper`, whose functions read `offered_brands()`: the brands with a
  page, with the figure the page and the facets give, whatever the sort. The include used to list
  every Brand record and drop an empty one only when sorted by count: a public shop's home page
  offered a brand with no published product, whose card led to an empty catalogue. With no brand
  to offer it draws nothing (#36), and builder's pruning of an empty include asks the same question
  (`empty_includes.has_pictured_brands`, bvisible/builder@d33cd9bf). Its tests hand the component a
  fixed answer through the render context (a context variable wins over the jinja method), so they
  do not depend on what the test site carries.
- **The skeleton's `<style>` gave the product areas their 10px margin**: skipping the skeleton
  lost it, and the grid rose 26px under the toolbar. `add_product_loader_styles()` injects the
  styles alone, on both paths.

- **`/llms.txt`** (`seo/llms.py`, lot 4): a short Markdown card of the site for language models
  (llmstxt.org) — its name, its first-level categories and brand pages with their addresses, its
  delivery and return promises, store hours and contact, the sitemap under `## Optional` (the
  format's own section name, left untranslated). **Never a price**: a price copied into an answer
  outlives the next change. None on a business-only site. Google says it does not use the file;
  nothing is expected of it (study, note 05).
- **Visits from AI assistants** (`seo/ai_referrals.py`, report `Visits From AI Assistants`, lot
  4): a visit belongs to an assistant by its referrer's host (chatgpt.com, perplexity.ai,
  gemini.google.com, copilot.microsoft.com, claude.ai…) or its `utm_source`, which ChatGPT adds to
  the links it gives. It reads Web Page View, which Frappe fills only once view tracking is on in
  Website Settings (off by default, per instance): the report says so instead of showing an
  empty table as if nobody came.
