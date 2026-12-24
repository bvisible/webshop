---
paths:
  - "webshop/public/scss/**"
  - "webshop/webshop/utils/assets.py"
  - "webshop/webshop/tests/test_{stylesheet_inks,carousel_styles,mobile_menu_styles,tooltip_widths}.py"
---
<!-- //// Neoffice — added file (no upstream equivalent): the tokens, the buttons and the ground every page of the shop stands on. -->

# Styles: tokens, buttons, ground

> **No `<style>` lives in a template any more** (lot 0a, 2026-09-11). Page styles
> are partials of the shop bundle (`public/scss/webshop_*.scss`); a component a
> Builder page can include (product carousel, brand carousel, opening hours) has its
> own `<name>.bundle.scss` and prints it itself, once per request, through
> `utils/assets.py::component_css` — a Builder page loads neither
> `web_include_css` nor `web_include_js`. Two exceptions on purpose:
> `www/maintenance.html` (a self-contained page) and two rules in `macros.html`
> (a fragment rendered inside Builder pages).

> **A rule inline on one page becomes a rule on every page once bundled.** The
> harness found six: `thank_you.html` capped `.website-image` at 50 px and the main
> picture of every product page became a thumbnail; `my_addresses.html` restyled
> `.card`, `.card-title` and `.badge` (Bootstrap classes), `cgv.html` `.page-title`,
> `gift_cards.html` `.badge-dark`, `payment-success.html` `.progress-bar`, and
> `item.html` put `html { scroll-behavior: smooth }` on the catalogue too. Every
> page-local rule is scoped on its page's root class (added to the template when it
> had none: `.thank-you-page`, `.my-addresses-page`, `.cgv-page`). When moving
> styles, list the selectors that are Bootstrap's or an element's before trusting
> a green diff.

### The shop's design tokens (`--wsh-*`)

`public/scss/webshop_tokens.scss` is the one place a colour, a radius, a shadow or
a duration is written; every other partial draws with `var(--wsh-…)`. Each token
reads the site chrome's variable first (Builder's `theme_variables.html` puts
`--primary-color`, `--text-color`, `--radius`, `--shadow`, `--transition`… on every
page, the shop's included), then Frappe's token, then a literal equal to what the
shop drew before it had tokens. Names say what a thing *means* — `--wsh-muted`,
`--wsh-line`, `--wsh-ok-soft` — never what colour it is. The partial is imported
first by the shop bundle and by every component bundle a Builder page can include.

> **Builder's `--transition` is a duration and an easing (`200ms ease`), not a
> shorthand.** `--wsh-motion` aliases it and is used as `transition: all
> var(--wsh-motion)`; writing `transition: var(--wsh-motion)` yields an invalid
> declaration and no transition at all.

> **`color: #fff` means two different things.** On a block that paints
> `--wsh-primary`, white is `--wsh-on-primary` (Builder's `--primary-text`, which a
> light brand colour sets to dark); anywhere else it is `--wsh-on-ink`, white on a
> dark badge or overlay. A shadow's depth is read off its **blur**, not its alpha:
> `0 1px 2px rgba(0,0,0,.3)` is `--wsh-shadow-sm`, `0 16px 60px rgba(0,0,0,.08)` is
> `--wsh-shadow-lg`. A flat chrome sets the shadows to `none` and the shop goes flat.

> **A block painted with `--wsh-text` writes with `--wsh-bg`.** The text colour is dark on a
> light site and light on a dark one, so the block inverts with the site and its ink must
> too; the pager's current page and the active view toggle always did. The active-filter
> chip, the second-hand badge, the loyalty tooltips, the disabled button's tooltip, the
> video tile's play mark under the cursor and two Bootstrap badges wrote white on it, and
> vanished on a dark site (1.09:1, 2026-09-14) while the audit said 0: the chip only exists
> once a filter is on. `tests/test_stylesheet_inks.py` refuses the pair, and a badge, button,
> chip or tooltip painted that way without naming its ink (Bootstrap's is white). A state
> that needs a click is audited with `WEBSHOP_CONTRAST_CLICK` (e2e README).

> **The opening-hours block keeps its own tokens, namespaced `--wsh-oh-*`** and
> reading the shop's; its dark-scheme and footer variants are the block's own
> design. Two token families sharing a name would silently shadow each other.

> **Measured on osiris (2026-09-11), 0.5–2.5 % of pixels moved on 13 pages and no
> height changed:** inputs and cards took the chrome's corner radius, muted text
> took the chrome's 60 % tint, input borders went from `#999` to the line token.
> Left as literals on purpose: Google's brand colours on the sign-in button, the
> white glass buttons over photos, three status borders in the checkout and cart.

> **`--wsh-primary` is the page's action colour, not the brand's primary.** It reads
> `--btn-primary` first: the token the site chrome fills, since Builder 806e0c18
> (2026-09-13), with what its own buttons wear — the primary when it reads on the page
> background, a deeper shade of it when it is pale, the secondary when the primary *is*
> the background, the text colour last (`header_footer.py::button_colours`) — and the
> token frappe's own `.btn-primary` reads. `--wsh-on-primary` reads `--btn-primary-text`.
> On a site whose primary is its page background, the raw primary painted an invisible
> "add to cart" next to a readable header button. Without the chrome (a plain frappe
> site, or one whose chrome predates the token), everything falls back to the primary,
> which is what the shop drew before.

### The shop's buttons (`webshop_buttons.scss`)

The site chrome draws every button of a site through `:where(.u-btn)` — inline-flex,
12px 24px, the site's radius, the body font at .95rem / 500, line-height 1 — and the
shop drew its own (Frappe's 6px 16px at 14px, a 4px radius whatever the site, a buy
button at 600), so a customer crossed a visible seam between a page and the shop of the
same site. `webshop_buttons.scss` writes the shape once, as a mixin the product page and
the variant footer include, gives every `.btn-primary` the action colour and its label,
and draws `.btn-outline-primary` / `.btn-secondary` like the site's outline (transparent,
the ink, a `currentColor` border, a 12 % tint under the cursor). Small buttons, the
pager, the spinner keys, the catalogue's view toggle (whose active button wears
`.btn-primary` as a state) and the tile's quiet button keep their own size.

> **Measure the parity where the shop draws.** The chrome's `:where(.u-btn)` rule is on
> the shop's pages too, so an `<a class="u-btn u-btn--primary">` injected into a shop
> page is the reference, measured on the same page: `13-site-buttons.spec.js` compares
> the buy button, the cart's and the checkout's buttons with it, and the outline buttons
> with `.u-btn--outline`. Measured on osiris and on a client site on 2026-09-13: 41.2 px,
> identical padding, radius, font and colours.

> **`.font-md` pins 14px with `!important`** (`webshop_cart.scss`, upstream's) and the
> cart's and the checkout's buttons carry it in their markup: the mixin overrides it on
> the buttons it shapes — the size of a button is the system's, not the markup's.

### The ground under the shop's pages (`webshop_ground.scss`)

Every page the shop renders carries `body.product-page` — upstream's name for the
product page alone; the shop gives it to all of its pages, and **a new page controller
must set `context.body_class = "product-page"` too**, or it keeps Frappe's light-ground
literals. Under that class, `webshop_ground.scss` re-anchors Frappe's own tokens
(`--text-color`, `--heading-color`, `--text-muted`, `--text-light`, `--icon-stroke`) on
the `--wsh-*` tokens inside the page wrapper and the chrome's title band, makes every
card the shop draws a chrome surface (`.frappe-card`, `.category-card`), and gives
Frappe's controls (inputs, selects, default and outline buttons, tabs, the current page
of the pager) the tokens.

> **A light chrome proves nothing for a dark one.** The tokens read the chrome, so their
> values only exist once a real site renders them. The theme shipped to a dark reseller
> site on 2026-09-11 with the product title, the filter heading, the search icon and the
> hearts dark on dark: the chrome's own rule of 2026-09-09 (`body.product-page … { color:
> #1f272e }`, written while the shop painted a white ground whatever the site) turned the
> shop's ink dark once the shop followed the chrome. And the reverse on a card Frappe
> paints white: the shop's light `--wsh-text` on `--card-bg`. Before a client deploy, run
> `tests/e2e/visual/contrast.mjs` against **that** site (see the e2e README).

> **`var(--x)` resolves where the property is defined, not where it is read.**
> `--wsh-text: var(--text-color)` on `:root` keeps the chrome's value even when an
> ancestor redefines `--text-color` — which is what lets the ground re-anchor Frappe's
> tokens on the shop's. At equal specificity the chrome's inline sheet (in the body) comes
> after the bundle (in `<head>`): the element in the selector (`div.page-content-wrapper`,
> `section.site-page-header`) is what wins.

> **Frappe's literal inks get a floor; Frappe's surface tokens follow the chrome** (2026-09-14).
> Frappe's and ERPNext's bundles compile some inks from Bootstrap's light-ground variables:
> every heading `#171717`, a `.table`'s text `#525252`, `.text-dark` `#383838 !important`,
> `.text-muted` `#7c7c7c !important` and `.badge-secondary` white on that grey (3.97:1 on a dark
> site, 4.17:1 on a light one: the catalogue's "Filtres actifs", its pager, the toolbar's
> active-filter badges; they now read the site's muted ink, its text at 60 %), a
> white `.card`, ERPNext's `.order-items` gray-700, the account page's `--gray-900/700`. On a
> dark site the cart line's name, "Résumé du paiement", the checkout's headings and the
> summary's figures were dark on dark, the cart summary's labels white on a white card. The
> ground floors them behind `:where(body.product-page)` — the exact weight of the bundle's rule,
> winning because the shop's bundle loads after Frappe's and ERPNext's, so any rule of the shop
> (one class or more) still beats it — and points Frappe's surface tokens (`--fg-color`,
> `--card-bg`, `--control-bg`, `--modal-bg`, `--popover-bg`, the avatar's) at the chrome's on the
> body, so web forms, dialogs, toasts and the portal's cards follow. `--wsh-line-strong` is mixed
> from the chrome's ink and ground: it read Frappe's `--gray-300`, a literal no chrome
> redefines, and outlined the quantity box, the notes field and the upcoming checkout steps in
> white. A heading inherits: it reads like the box it sits in.

> **The customer's account pages are the shop's.** Frappe renders them (the portal menu's
> routes — orders, invoices, addresses, gift cards… — and `/me`, `/update-password`), so they
> never got the scope class: on a dark site they sat on Frappe's gray-50 with the chrome's light
> ink on white cards and forms. `shopping_cart/utils.py::update_website_context` adds
> `product-page` to them (`is_account_page`; the hook runs after the page's own `get_context`,
> so it adds, never overwrites), and `--body-bg-color` is the chrome's ground.
> `tests/test_account_pages.py` is in the CI's blocking list.

> **The shop's pages sit on the chrome's grid** (2026-09-14). The chrome lays its header, footer
> and title band on `--container-width` with `--container-padding` (`-tablet` under 768px,
> `-phone` under 576px — the thresholds of `header_styles.html`); the shop sat in Frappe's
> `main.container` (1290px, 5rem of padding from xl), so its content started 50 to 90px right of
> the logo and of the title above it — more once a site set its own grid (1440 / 48). The ground
> gives the page's outer container the chrome's grid: `main.container` under the page wrapper,
> the product breadcrumbs' container, and on an account page Frappe's container holding the
> portal sidebar (`:has(> .row > .main-column)`); a container nested in it — the checkout's
> second page wrapper, an account page's main column — adds no gutter, and the checkout's
> narrow-screen padding reset keeps to its nested container. Fallbacks are Frappe's values.
> Measured with the stylesheet served locally against a client's two sites, then deployed on
> osiris: the shop's content box equals the header's and the title band's to the pixel, at 1400,
> 1680 and 700px (`preview_grid`-style probe: content box = rect ± padding). The category page's cards
> were upstream's 300px squares with a 30px margin in a wrapping row: on a narrower grid they fell
> to two per row with a third of the width empty — the row is a filling grid now (auto-fill, 240px
> minimum), and its search bar and card column take the grid's edges. The visual harness caught it
> (`compare.py before after`: the page grew by 1440px); read its `height` column, not only pixels. The catalogue's
> tile row kept Bootstrap's -15px pull while its columns padded 6px: the first picture started 4px
> outside the grid (20px instead of 24 on a phone). The row's pull and the columns' gutter are one
> variable now (`--wsp-tile-gutter-half` on `#products-grid-area`).

> **The status shades follow the ground.** `--wsh-ok-strong` is
> `color-mix(--wsh-ok 70%, --wsh-text)` and `--wsh-ok-soft` `color-mix(--wsh-ok 14%,
> --wsh-bg)` (same for warn and danger): the text shade lightens and the box darkens on
> a dark site, and both stay within a few units of the old literals on white. A state
> button (the active view toggle, the current page) inverts the ink instead of using the
> primary: on one site the primary colour *is* the page background.

> **A CSS-only change deploys with `bench build --app webshop` and `clear-cache`, no
> restart** — the bundle hash sits in a Redis cache, not in the workers. Through the
> neoservice hop, run a long build under `nohup` and read its log: the hop closes the
> connection mid-build.
