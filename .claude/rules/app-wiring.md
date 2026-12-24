---
paths:
  - "webshop/{hooks,site_menu_links,site_sales_terms}.py"
  - "webshop/patches.txt"
  - "webshop/patches/**"
  - "webshop/setup/**"
  - "webshop/webshop/crud_events/**"
  - "webshop/webshop/api.py"
  - "webshop/webshop/doctype/{webshop_settings,website_item,override_doctype}/**"
---
<!-- //// Neoffice — added file (no upstream equivalent): how the app plugs into Frappe (endpoints, hooks, patches, fields, settings). -->

# Wiring: endpoints, events, patches, settings

## Common Development Tasks

### Adding a New API Endpoint

1. Add whitelisted function to `webshop/webshop/api.py`:
   ```python
   @frappe.whitelist(allow_guest=True)
   def my_endpoint(param):
       # Implementation
       return {"result": "data"}
   ```

2. Call from JavaScript:
   ```javascript
   frappe.call({
       method: "webshop.webshop.api.my_endpoint",
       args: {param: "value"},
       callback: (r) => console.log(r.message)
   });
   ```

### Adding a New Template Include

1. Create template file in `webshop/templates/includes/my_component.html`
2. Document context variables and usage in `webshop_core_templates_guide.md`
3. Include in parent template: `{% include "templates/includes/my_component.html" %}`
4. Pass context from Python controller or register Jinja method in `hooks.py`

### Working with DocType Events

1. Create event handler in `webshop/webshop/crud_events/[doctype]/my_event.py`:
   ```python
   def execute(doc, method=None):
       # Event logic
       pass
   ```

2. Register in `hooks.py` under `doc_events`:
   ```python
   doc_events = {
       "Item": {
           "on_update": ["webshop.webshop.crud_events.item.my_event.execute"]
       }
   }
   ```

### Creating Database Patches

1. Create patch file in `webshop/patches/descriptive_name.py`:
   ```python
   import frappe

   def execute():
       # Patch logic
       pass
   ```

2. Add to `webshop/patches.txt`:
   ```
   webshop.patches.descriptive_name
   ```

## Fields and settings

### Webshop Settings

The `Webshop Settings` DocType controls all webshop features:
- Enable/disable checkout, guest cart, field filters
- Configure price lists, quotation series, products per page
- Access via `frappe.get_doc("Webshop Settings")`

### Website Items vs Items

- **Item**: ERPNext's core inventory item DocType
- **Website Item**: Webshop-specific item representation with web fields (route, web_item_name, website_image, etc.)
- Items automatically sync to Website Items via `crud_events.item.update_website_item`, which only names Commera's `webshop_catalog/item_sync.py` since 2026-12-24: change it there

- **A visitor reads the settings' display switches, never the document** (neoffice-maintenance
  #711): `get_shopping_cart_settings` (allow_guest) and the listing API answered all of Webshop
  Settings — the assistant's model endpoint, its Raven channel, its token price. Over HTTP both
  answer `public_settings()`; a switch a page's script must read goes into `PUBLIC_SETTINGS`
  (`webshop_settings.py`), and Python callers keep the whole document.

> **`enable_checkout` used to drop back to 0 in silence.** Upstream's
> `validate_checkout` only looked at the single `payment_gateway_account` field, which
> the modern checkout does not read — it reads the `payment_methods` table. A shop that
> had filled the table saw the tick undo itself on save, with no message anywhere. The
> table counts now, and a refusal says so.

> **What CI found that the server could not.** Three suites passed on
> `prod.local` only because earlier runs had left their data behind:
> `multi_warehouse` (its customer), `item_review` (the contact linking user to
> customer), `variant_selector` (its variants). And a real defect: a fresh
> install created **3 custom fields out of 20** — `install-app` marks
> `patches.txt` as applied instead of running it, so a new shop started without
> `custom_idempotency_token`, and the first query in `create_payment_request`
> raised `Unknown column`, which the blanket `except` turned into "error
> creating the payment request". Nobody could pay. Fixed in
> `webshop/setup/install.py`: **a patch that creates a field belongs in
> `FIELD_PATCHES_RUN_AT_INSTALL`.**
