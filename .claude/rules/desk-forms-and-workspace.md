---
paths:
  - "webshop/public/js/override/**"
  - "webshop/webshop/workspace/**"
  - "webshop/webshop/{number_card,dashboard_chart,dashboard_chart_source,webshop_dashboard}/**"
  - "webshop/webshop/doctype/*/*.js"
  - "webshop/setup/desk.py"
  - "webshop/webshop/tests/test_desk.py"
---
<!-- //// Neoffice — added file (no upstream equivalent): the shop's workspace, its forms and the buttons drawn on them. -->

### Where the features live on the desk

The workspace `Webshop` (`webshop/webshop/workspace/webshop/`) sits next to
`Website` in the same module, with counted shortcuts and four cards; forms get their buttons from
`doctype_js` (Item, Item Group, Brand) and their connections from
`override_doctype_dashboards` (Customer, Sales Order, Sales Invoice,
Quotation) plus `purchase_follow_up_dashboard.py`. `webshop.webshop.tests.test_desk`
checks all of it on a fresh install.

> **The Neoffice theme deletes, after every migrate, every workspace that no
> App Customization lists** (`neoffice_theme/migrations/cleanup_workspaces.py`
> builds the sidebar from those), and Frappe's sync imports a workspace file
> only once — a deleted record never comes back. `webshop/setup/desk.py`
> (`after_install` and `after_migrate`) re-imports the file when the record is
> missing and lists the workspace under the customization that carries
> `Website`. A workspace shipped without that registration lives exactly one
> migrate.

> **Deleting a standard Workspace in `developer_mode` deletes its source
> folder** from the app (`Workspace.on_trash`). `git checkout` brings it back.

> **A custom button added from a server callback does not survive.** `refresh`
> runs several times while a form settles and each run rebuilds the action bar, so
> a button added when a late callback returns is wiped by the next redraw — it
> shows as a group that appears, then vanishes (a dashboard indicator dies the same
> way). Fetch once, keep the answer on the form, and draw **synchronously** on every
> refresh after that; forget it before `reload_doc()`. See
> `public/js/override/sales_order.js`.
