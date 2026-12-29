<!-- //// Neoffice — added file (no upstream equivalent): the fork's guide, read by Claude Code. -->
# CLAUDE.md

> **A rulebook, not a log: 25 KB and 300 lines at most.** What only matters when you touch some files goes to `.claude/rules/<subject>.md`
> (its `paths:` loads it when one of those files is opened); a measure, a decision or an incident goes to `docs/agent-notes/`.
> Here: what binds every task, in one to three lines with the reason, and where the rest is (last table).

## What this is

Webshop is the online shop of ERPNext, a Frappe app: catalogue, cart, checkout, payments, gift cards, loyalty, reseller tools, SEO, chat assistant.
This repository (`bvisible/webshop`) is our fork of `frappe/webshop`, and it is **public**. We work on the branch `version-16`
(`version-15` is abandoned since 2026-12-29; what a last session still pushes there is merged into `version-16` by a workflow). **This app is being replaced by another one, Commera: nothing new is built here** (see "Rules").

## Commands

They run in the bench of a server, never against a customer's site.

```bash
# Python: one module, on the clone of the development site, never on prod.local
bench --site prodclone.local run-tests --skip-test-records --skip-before-tests --module webshop.webshop.utils.test_discount_query

# Assets: every change to public/js or public/scss; a stylesheet alone needs no restart
bench build --app webshop
bench --site <site> clear-cache

# DocTypes, patches, custom fields
bench --site <site> migrate

# Translations: new strings into main.pot, then the .mo that Frappe reads
bench generate-pot-file --app webshop
bench --site <site> compile-po-to-mo --app webshop && bench --site <site> clear-cache

# The CI. Without --repo, gh answers for the upstream repository
gh run list --repo bvisible/webshop
gh workflow run tests-16.yml --repo bvisible/webshop --ref version-16

# Browser tests (Playwright). `npm test`, never `npx playwright test`: npx fetches a second Playwright and every spec fails to load
cd tests/e2e && npm install && npx playwright install chromium
npm test                # everything; also test:customer, test:guest, test:b2b, test:mobile, test:payment, test:multisite
npm run visual:capture  # before and after a change of template or style, then visual:compare
```

- **PO files are filled in place.** Never `bench update-po-files`: it rewrites the whole file and loses entries. `webshop/locale/*.po` and `main.pot` are
  committed; a `translations/<lang>.csv` is never added, Frappe would read the PO first and ignore it.
- **Format and lint: ruff** (110 columns, tabs, double quotes), set in `pyproject.toml` and run by `.pre-commit-config.yaml`. That file is upstream's: its
  `no-commit-to-branch` hook refuses a commit on `version-15`.
- **A push that only touches `css`, `js`, `md`, `html` or `csv` does not start `ci.yml`**: a change of template or script is
  not tested by the push: open the page.

## Map of the code

| Where | What |
|---|---|
| `webshop/hooks.py` | everything the app plugs into: `doc_events`, scheduler, page renderers, routes and redirects, portal menu, overridden classes, jinja methods |
| `webshop/webshop/api.py` | the listing's endpoints, open to visitors |
| `webshop/webshop/product_data_engine/` | the catalogue's query (`query.py`), its facets (`filters.py`), the shared scope (`catalogue_scope.py`), what a listing page needs (`listing_context.py`), brand pages |
| `webshop/webshop/shopping_cart/` | the cart (an ERPNext `Quotation`), the visitor's cart, the shop's rights over it (`shop_rights.py`), paying without a gateway, the order of a card payment in progress (`pending_order.py`), gift cards |
| `webshop/controllers/payment_handler.py` | payment requests and the gateways' callback |
| `webshop/webshop/doctype/` | the DocTypes; `override_doctype/` holds our classes of Item, Item Group, Sales Invoice, Payment Request |
| `webshop/webshop/crud_events/` | one folder per DocType we listen to |
| `webshop/webshop/multi_site.py` | several shops on one ERP: the site's tariff (`effective_price_list`), what it hides (`excluded_item_names`) |
| `webshop/webshop/variant_selector/` | the variants, their cache, their chips |
| `webshop/webshop/{assistant,quick_order,catalogue,partner_api,seo,auth}/` | the chat bubble, the restocking page, the reseller's catalogue, `/partner/v1`, what engines read, accounts |
| `webshop/webshop/multi_warehouse/` | three names of Commera's engine, and its test |
| `webshop/webshop/utils/` | the rest: product card, stock, prices, promises, pictures, mails, second-hand, store hours, translations of content |
| `webshop/templates/` | `pages/` (controller, template and script of each page), `includes/` (parts a Builder page can carry), `generators/` (product and category pages) |
| `webshop/www/` | pages by folder: `all-products`, `shop-by-category`, `brand`, `occasions`, `quick-order`, `my-brand`, `my-catalogues`, `my-integration`, `store-hours`, sitemaps |
| `webshop/public/` | `js/` and `scss/`; the entry points are `web.bundle.js` and `scss/webshop-web.bundle.scss`; `dist/` is built, never committed |
| `webshop/patches/`, `webshop/setup/` | migrations; what an installation and each migrate replay |
| `tests/e2e/` | the browser tests, the visual harness and the contrast audit |

## Rules that bind every task

### The repository
- **Public: never a customer's name**, brand, domain, person, data or screenshot, in code, comments, tests, fixtures, translations or commit messages.
  Describe the case ("a dark reseller site"); an issue number of the private tracker carries the identity. A pushed name cannot be taken back.
- **English everywhere in the source**, the text given to `_()` included; the French a visitor reads lives in `webshop/locale/fr.po`.
- **Mark every change to upstream's code** with `//// Neoffice — <why>` behind the comment sign of the place where the line sits; a file we add says
  `//// Neoffice — added file (no upstream equivalent)` in its first 12 lines. What cannot carry a comment (JSON, PO, images) goes in
  `NEOFFICE_FORK_MARKERS.md`. An unmarked change is lost at the next upstream merge, without a conflict; that file also lists what a merge must not bring back.
- **RediSearch is gone on purpose** (tracker #223, the search is plain SQL): at a merge, keep ours.

### Commera replaces this app
- **A new feature, screen, setting or look goes to Commera** (`bvisible/commera`), never here, and nobody starts work here to make this shop better.
  This app serves the shops that have not moved yet: on Frappe 15, then on Frappe 16 until each one passes to Commera.
- **What is still fixed here**: a defect that stops a shop in service (an order, a payment, an amount), security, and what keeps the app running on both
  versions. Look in Commera first: the same defect may be there, and that is where it matters.
- **Commera must be in the bench: this app imports it.** `multi_warehouse/{sources,delays,procurement}.py` and `crud_events/item/update_website_item.py` are
  only names of Commera's modules (`commera/multi_warehouse/`, `commera/webshop_catalog/item_sync.py`). Change the engine there, never write a copy back here.
- **Where Commera is awake and its box is ticked, it answers `/partner/v1`** instead of this app (`partner_api/renderer.py`).

### What a visitor may see and do
- **Hiding a control is not a permission.** An endpoint takes the identity from the session, never from an argument, and a document named over HTTP must be
  the caller's (`_refuse_foreign_reference`). Dicts name their fields one by one: no buying price, no valuation, no supplier ever leaves.
- **A visitor reads the settings' display switches, never the document**: a switch a page's script needs goes in `PUBLIC_SETTINGS`
  (`webshop_settings.py`). The whole of Webshop Settings, model endpoint included, was once served to anybody.
- **A portal customer reads neither Item nor Account**, and must not: the shop prices and saves their cart through `shop_rights()` / `save_as_shop()`.
- **Test with three identities**: anonymous, Website User (the one everybody forgets), staff. Administrator passes everything by construction.
- **Nothing starts mailing or calling a third party because a site migrated**: flows, IndexNow and digests are created switched off, the merchant ticks them.

### One rule in one place
- **Every surface that offers products reads one scope**: `published`, `sold = 0`, visible on this site, variants and gift cards as the shop says. SQL renders
  `ProductQuery.where_conditions`, facets start from `ProductFiltersBuilder.scope()`, anything else from `catalogue_scope.visible_item_filters()`.
- **A price shown is the price the cart will charge**: `customer_price_list()` then `price_of()` (`utils/customer_pricing.py`), never the shop's list for everyone.
- **"Add to cart" has one rule**, `validate_cart_line()`: a new way in calls it, never copies it.
- **Availability for engines comes from `seo/availability.py`**, never from `product_info.in_stock`, filled only when the shop displays its stock.
- **A product's facts for the outside come from `seo/facts.py`**: the page, its JSON-LD, the feeds, the sheet and the score cannot say two things.
- **A category or a brand is printed through `webshop_label`**, never `_()` alone, and the label never goes in a `data-value`, an `id`, an `href` or a lookup.
- **One product card**, `templates/includes/product_card.html`; the scripts only append what the server rendered.
- **A summary prints `total`, the taxes, then `-discount_amount`** in the cart, the checkout (template and `checkout.js`), the thank-you page and Builder's
  cart drawer: change one, change them all.

### Pages and styles
- **`__()` resolves nothing on a website page** outside a short list kept by the Neoffice theme: seed the text from the template
  (`window.product_translations`, `window.webshop_checkout_labels`) or add it to that list, or it prints in English.
- **A new page controller sets `context.body_class = "product-page"`**, or it keeps Frappe's light ground on a dark site.
- **Colours, radii, shadows and durations are `var(--wsh-…)`** (`webshop_tokens.scss`), and no `<style>` lives in a template: page styles are partials of the
  bundle, scoped on the page's root class, since a rule written for one page applies to all once bundled.
- **A page's script asks the server with its own `fetch`** when a 429 or a 502 must be told: `frappe.call` never runs its error callback on them.

### Tests and patches
- **A new test module is named in `ci.yml` in the same commit**, in the blocking list, or the workflow goes red.
- **`ci.yml` runs on stock ERPNext on purpose**: `get_price` has no `warehouse` keyword there (`TypeError`) and crashes on a priced item with no rule
  (`UnboundLocalError`). Code that must hold there catches both.
- **A green test is not a test**: read what it asserts, see it red once, and read the number of skipped ones, which look like passed ones.
- **A patch that creates a field also goes in `FIELD_PATCHES_RUN_AT_INSTALL`** (`setup/install.py`): an installation marks `patches.txt` as done without
  running it, and a shop was born where nobody could pay. A line of `patches.txt` never ships without its module.

## Traps that cost dear

- **Never name a Link field `customer_group`**, nor link a rule's target to Item Group or Brand: Frappe fills it with the session's default at insert time.
- **A GET is never committed**, and `frappe.Redirect` ends the request: commit before it. `frappe.sendmail` commits on its own, which breaks a savepoint.
- **`frappe.set_user()` in a web request spoils the session of whoever made it**: queue a job, or use `shop_rights()`.
- **A page whose controller raises answers 403 to everybody**: a wrong setting must cost its own block, never the page.
- **A background job starts in English**: `frappe.set_user_lang(user)` before it writes for a person, the language given back in a `finally`.
- **A Single survives `frappe.db.rollback()`**: a test that writes Webshop Settings reconfigures the site (`snapshot_webshop_settings()`). And
  `has_column` on a Single raises: ask `frappe.get_meta(...).has_field()`.
- **`bench clear-cache` empties Redis**, and every update runs it: a counter that matters is written to a row.
- **`frappe.generate_hash(txt)` ignores its text on v15**: a cache key made from it never hits. Use `hashlib`.
- **A `frappe._dict` cannot carry a key named `values`, a Document a field named `flags`**: both names are already taken by Python and Frappe.
- **In a template, `{% set _ = … %}` kills the translation function**, and `{index}` or `{next}` anywhere in a page, scripts and comments included, are
  replaced by Frappe before they reach the browser.
- **A `/* … */` marker outside a `<style>` or a `<script>` prints on the page**: `{# … #}` in Jinja, `<!-- … -->` in HTML.
- **A Data field comes back HTML-escaped from the database**: decode it once before a template escapes it again.
- **After waiting on a row lock, read `FOR UPDATE`**: a plain read still sees the snapshot taken before the wait.
- **A naming series serialises everything inserted under it** until the commit: no series on a document created before a slow call.
- **Deleting a standard Workspace in `developer_mode` deletes its folder from the app**; `git checkout` brings it back.

## Where is what

A file of `.claude/rules/` loads by itself when you open a file it speaks of; read it by hand when you only plan or answer a question.

| Subject | File |
|---|---|
| Endpoints, events, patches, Webshop Settings, installation | `.claude/rules/app-wiring.md` |
| Desk forms, their buttons, the workspace | `.claude/rules/desk-forms-and-workspace.md` |
| Templates, strings of a website page, headings and titles | `.claude/rules/page-templates-and-strings.md` |
| Tokens, buttons, the ground, dark sites, the grid | `.claude/rules/styles.md` |
| Catalogue, facets, category page, one scope | `.claude/rules/listings-and-facets.md` |
| Product card, tile, carousels | `.claude/rules/product-card.md` |
| Product page, variant selector, several warehouses | `.claude/rules/product-page.md` |
| WebP copies, first pictures, videos | `.claude/rules/pictures-and-videos.md` |
| Second-hand units, "sold" | `.claude/rules/second-hand-units.md` |
| Cross-sell, follow-ups, abandoned carts | `.claude/rules/cross-sell-and-shop-mails.md` |
| Payment methods, held orders, coupons, the checkout's markup | `.claude/rules/checkout-and-payment.md` |
| Gift cards | `.claude/rules/gift-cards.md` |
| Accounts, sign-in, visitors' carts, the three identities | `.claude/rules/accounts-and-sign-in.md` |
| Quick order, order as a spreadsheet | `.claude/rules/quick-order.md` |
| Reseller: brand, sheet, PDF catalogue | `.claude/rules/reseller-catalogue.md` |
| Reseller: files, feeds, shared links | `.claude/rules/reseller-files-and-feeds.md` |
| Partner API | `.claude/rules/partner-api.md`, contract `webshop/webshop/partner_api/openapi.yaml` |
| JSON-LD, variants as one page, codes, the site's identity | `.claude/rules/seo-product-markup.md` |
| Sitemaps, robots, redirects, brand pages, llms.txt | `.claude/rules/seo-crawl-and-addresses.md` |
| Google feed, IndexNow, titles, picture descriptions | `.claude/rules/seo-feeds-and-texts.md` |
| SEO score | `.claude/rules/seo-score.md` |
| Other languages | `.claude/rules/multilingual.md` |
| Chat assistant: tools, limits, abuse | `.claude/rules/assistant.md` |
| Chat assistant: what to run after a change of prompt, tool or model | `.claude/rules/assistant-quality-battery.md` |
| Chat assistant: throughput, counters, log, samples | `.claude/rules/assistant-usage-and-samples.md` |
| Store hours, public holidays | `.claude/rules/store-hours.md` |
| Maintenance mode | `.claude/rules/maintenance-veil.md` |
| Python tests | `.claude/rules/python-tests.md` |
| Browser tests, visual harness, contrast audit | `.claude/rules/browser-tests.md`, usage `tests/e2e/README.md` |
| The workflows | `.claude/rules/ci.md` |
| Includes a Builder page can carry, and their context | `webshop_core_templates_guide.md` |
| Our divergence from upstream, its base, what a merge must not undo | `NEOFFICE_FORK_MARKERS.md` |
| The former guide's general part, kept word for word | `docs/agent-notes/general-guide.md` |
| Passages of the former guide that are no longer true, and what replaced them | `docs/agent-notes/superseded.md` |
| Which commit brought each section of the former guide | `docs/agent-notes/section-origins.md` |
| Studies, plans and measures | Obsidian: `Neoffice/SEO-GEO-Shopping/`, `Neoffice/Catalogue-Revendeur/`, `Neoffice/Multilingue-Boutique/` |
