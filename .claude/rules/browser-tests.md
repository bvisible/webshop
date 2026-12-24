---
paths:
  - "tests/e2e/**"
---
<!-- //// Neoffice — added file (no upstream equivalent): the Playwright suite, the visual harness and the ways they lie. -->

### Browser tests — that the pages actually work

`tests/e2e/` — Playwright, ~90 tests across desktop, mobile, B2B and multi-site. They cover
what the endpoints cannot say: sign-in, account creation, catalogue, cart
(including multi-warehouse), the four-step checkout, and **a real Stripe charge**
against test keys.

```bash
cd tests/e2e && npm install && npx playwright install chromium
npm test                # everything
npm run test:customer   # signed in, desktop
npm run test:guest      # signed out (sign-in, account creation, what a visitor must not reach)
npm run test:b2b        # the B2B tunnel, which has its own customer and its own page
npm run test:payment    # the Stripe scenarios
npm run test:multisite  # both domains (B2C / B2B)
```

Credentials live in `~/.config/webshop-e2e.env` (chmod 600), never in the repo.
Full setup, gotchas and cleanup: `tests/e2e/README.md`.

> **Use `npm test`, not `npx playwright test`.** `npx` pulls its own copy of
> Playwright, and two versions in the same run make every spec fail to load with
> "test.describe() called in a file imported by the configuration file" —
> an error that points at your spec and has nothing to do with it.

> **A skipped test reads exactly like a passing one.** A conditional
> `test.skip()` firing for the wrong reason leaves the summary green: one run
> reported "18 passed" while **23 tests were being skipped in silence**. After
> touching the suite, read all three numbers — passed, failed, *skipped*.

> **The Stripe specs create real documents** on the target site (Payment
> Request, Sales Order, Payment Entry) using Stripe's public test cards against
> a `pk_test_` key. No money moves, but the orders are real. Cleanup commands
> are in `tests/e2e/README.md`.

> **The suite buys the first product it finds — and a second-hand unit is one
> of a kind.** The newest product in the catalogue was a used unit with one
> piece in stock; the B2B spec ordered it for real, and seven cart tests then
> failed on an item nobody could add twice. `firstBuyableItem` (`fixtures/shop.js`) skips
> second-hand units, and every helper reads the product code from the buy
> button: the Builder cart drawer sits in the header and its lines carry
> `data-item-code` too. After a Playwright upgrade, run
> `npx playwright install chromium` first — otherwise every test is red with
> "Executable doesn't exist", and the shop has nothing to do with it.

### The visual harness, and what moving the styles taught

`tests/e2e/visual/` (`capture.mjs`, `compare.py`, `pages.json`) captures the shop's
pages before and after a change and says what moved, page by page, in pixels and in
height. It is the condition of every lot of the theme work (Obsidian note 19): a
change to the templates or the stylesheets is not done until the comparison is
read. Usage and the reasons behind each choice are in `tests/e2e/README.md`.

> **A capture is only worth what it excludes.** Three things had to be silenced
> before two captures of the *same* build agreed (0.00 %): the page is **not
> scrolled** (scrolling asks a listing for its next batches, and 96, 120 or 168
> products arrived depending on the server's load — lazy images are woken with
> `loading=eager` instead); transitions and animations are frozen (a sticky header
> caught mid-slide is a difference); and only `<main>` is captured — the site
> header, the theme's title block and the footer are the site chrome, which changes
> on its own: another session regenerated osiris' design during a verification,
> and every page "changed" by 30 %. A page captured on a 502 is `INVALID`, not
> compared. Read the `items` column before reading `MOVED`.

> **A picture with a `srcset` is pinned to the copy it shows before the capture**
> (`capture.mjs`, 2026-09-25). Capturing `<main>`, taller than the window, makes the
> browser lay out a larger area and pick other copies, which were not loaded when the
> shot was taken: the gallery's tiles came out empty on a page a visitor sees whole.
> And a tab the browser considers hidden (Claude in Chrome's, `visibilityState:
> hidden`) never starts a lazy image: force `loading = "eager"` before concluding that
> a picture does not load.

### Reading a page as a person does

> **Audit the cart full and the checkout step by step, signed in.** The audit said 0 on a dark
> site whose merchant then found the cart and the checkout unreadable: it had only ever read
> them as a visitor with an empty cart. `WEBSHOP_SID` + a filled cart +
> `WEBSHOP_CONTRAST_REVEAL=.step-section` reads every step; `WEBSHOP_CSS_OVERRIDE=<file.css>`
> audits a locally compiled stylesheet against the client's real chrome before it deploys.

> **`.filter({ visible: true })` before `.first()`** when a locator can match a hidden
> twin: the gallery draws one layout for a wide screen and a strip for a phone, and the
> other is in the DOM but hidden; `first()` alone picked the hidden one and the mobile
> image test failed while the desktop one passed.

> **A fixture that reads the whole page reads the neighbours too.** `firstBuyableItem`
> rejected any product whose page carried a `.condition-badge`, to skip one-of-a-kind used
> units; once the recommendations carousel badged its used items, every page carried one,
> the fixture answered "no product" and the suite skipped itself green (24 tests, 5
> skipped, none failed). It reads the buy column only now (`.product-condition`,
> `.wsp-buy .condition-badge`). Read the `skipped` count after every change to a tile.

> **A `sid` minted with `bench browse` expires within the hour.** A probe or a capture
> that still carries it silently runs as Guest: signed-in pages render as a visitor's
> (empty cart, 403 on an order) and a comparison against them means nothing. Mint again
> before a signed-in run, and print `frappe.session.user` in any probe that matters.

- `tests/e2e/specs/17-seo-crawler-view.spec.js` reads the pages with no JavaScript, the way AI
  crawlers and Google Shopping's checks do.
