---
paths:
  - "webshop/templates/**"
  - "webshop/www/**"
  - "webshop/public/js/*.js"
  - "webshop/public/js/product_ui/**"
  - "webshop/locale/**"
---
<!-- //// Neoffice — added file (no upstream equivalent): what breaks in a website page's template, script or translated string. -->

# Page templates and the strings they show

Catalogues: `webshop/locale/<lang>.po` only, filled in place, never `bench update-po-files` (CLAUDE.md, "Commands").

### Working with Translations

All user-facing strings must be wrapped with translation functions:

**Python**:
```python
from frappe import _

message = _("Product added to cart")
frappe.msgprint(_("Order placed successfully"))
```

**JavaScript (Website Pages)**:

For website pages (like all-products), use `window.product_translations` which is populated server-side via Jinja:
```javascript
// In the HTML template (index.html), translations are loaded like this:
window.product_translations = {
    "Search": {{ _("Search")|json }},
    "Add to Cart": {{ _("Add to Cart")|json }}
};

// In JavaScript, use:
const translations = window.product_translations || {};
const searchText = translations["Search"] || "Search";
```

**Note**: The `__()` function only works on Frappe Desk pages, NOT on website pages. Website pages must use `window.product_translations`.

**Jinja Templates**:
```html
<h1>{{ _("Welcome to our store") }}</h1>
<button>{{ _("Add to Cart") }}</button>
```

> **`__()` resolves nothing on the checkout either.** The sentences around the terms
> checkbox printed in English next to a link that *was* translated — the translations
> existed in `fr.po` all along, nothing could read them. `checkout.html` seeds
> `window.webshop_checkout_labels`, and `checkout.js` reads them through `say()`.

> **Precisely: on a website page `__()` resolves a CURATED LIST, nothing else.** The
> Neoffice theme injects into the page's `frappe.boot.__messages` the translations of
> `WEBSHOP_JS_STRINGS` (`neoffice_theme/website_translations.py`, about a hundred strings of
> `auth_dialog.js` and `checkout.js`). A string the list does not name stays English
> whatever `fr.po` says: the sign-in dialog's new close button read "Close" on a French
> shop (2026-09-25). **A `__()` string added to the shop's website scripts must also be added
> to that list** (neoffice-theme #33 for "Close"), or be seeded server-side like
> `webshop_checkout_labels`. A shop without the theme translates none of them.

## Traps of a template

> **A `/* … */` marker outside a `<style>` block prints on the page.** HTML has no
> such comment: the browser draws it as text. Two `//// Neoffice` markers had been
> written that way, just above the `<style>` they described, and both showed to
> customers — one of them right next to "Ajouter au panier" on every product page,
> the other on the catalogue. In a template the comment syntax follows *where the
> line sits*, not what it talks about: `{# … #}` in Jinja, `<!-- … -->` in HTML,
> `/* … */` only inside `<style>` or `<script>`. Marking a fork change is not a
> reason to reach for the wrong one.

> **Never name a throwaway variable `_` in a template.** `{% set _ = list.append(x) %}`
> assigns None to the translation function, and the next `_("…")` in the template
> raises `'NoneType' object is not callable` — on the pages where that `set` sits at
> top level, which is why only the single-picture page answered 500 while the mosaic
> pages, whose `set` lived inside a loop, rendered. Use `_appended`, `_ignored`,
> anything else.

> **Never write `{index}` or `{next}` in a page's template or script.** Frappe's TemplatePage
> replaces those two placeholders in the served HTML (a table of contents, a "next" link, for its
> documentation pages), inline scripts included: a template literal `${index}` in `checkout.js`
> reached the browser as `$<ol></ol>`, and the address options' ids with it (2026-09-25). Name
> the variable otherwise; a comment spelling the placeholder out breaks the script the same way.

> **`context.title` is the heading, not only the tab.** The site chrome prints it
> as the H1 and as the last breadcrumb, so a controller that suffixes it with the
> shop name for SEO ("Fleece | <shop>", reported on a client shop) writes that suffix
> on screen. The product page had the split since July (`context.html_title`, fed to
> `{% block title %}`); the category page got it on 2026-09-11, with
> `tests/test_item_group_page.py`. The suffix itself is
> `seo/site.py::shop_name()`: the site chrome's name first, Website Settings' `app_name` without a chrome.
