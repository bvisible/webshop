from . import __version__ as _version

app_name = "webshop"
app_title = "Webshop"
app_publisher = "Frappe Technologies Pvt. Ltd."
app_description = "Open Source eCommerce Platform"
app_email = "contact@frappe.io"
app_license = "GNU General Public License (v3)"
app_version = _version

# //// Neoffice — Commera holds the 15 types of the shop (Website Item, Webshop Settings…) since 2026-12-24: nothing here
# //// works without it, and a migrate refuses to start on a site that lacks it (setup/commera_first.py)
required_apps = ["payments", "erpnext", "bvisible/commera"]
before_migrate = "webshop.setup.commera_first.check"

web_include_css = "webshop-web.bundle.css"

web_include_js = "web.bundle.js"

after_install = "webshop.setup.install.after_install"
# //// Neoffice — added. Upstream only wires after_install, so a shop that was
# //// installed before a field/portal-menu change never got it: after_migrate
# //// re-runs our idempotent setup (custom fields, portal menu, workspace) on
# //// every deploy (6112d75f8c, 2026-08-29 "une installation neuve créait 3
# //// champs personnalisés sur 20"). after_clear_cache rebuilds the RediSearch
# //// index, which `bench clear-cache` drops without telling anyone — the shop
# //// search then returned nothing until someone rebuilt it by hand
# //// (ce5220b7e7 / 2c14d7c948, 2025-12-14 "auto-rebuild Redis search index").
after_migrate = "webshop.setup.install.after_migrate"
on_logout = "webshop.webshop.shopping_cart.utils.clear_cart_count"
# //// Neoffice — an account opened at once in the shop is confirmed by the first way back into it,
# //// which can only go through its mailbox (webshop/webshop/auth/confirmation.py, #691 D-9)
on_login = ["webshop.webshop.auth.confirmation.on_login"]
# //// Neoffice — the fork's sign-in by code (frappe.passwordless) offers no new account on a site for business
# //// accounts only: there an account is opened by a person at the shop, not by a mailbox (auth/code_sign_in.py)
passwordless_signup_closed = ["webshop.webshop.auth.code_sign_in.signup_closed"]
# //// Neoffice — and the mail speaks for the shop being served, not for the bench (auth/code_sign_in.py)
passwordless_brand = ["webshop.webshop.auth.code_sign_in.brand"]
on_session_creation = [
	# //// Neoffice — body re-indented from 4 spaces to tabs by our editor config
	# //// (no behaviour change). Kept as-is: reverting it would be a second
	# //// whitespace churn on top of the first. Expect whitespace conflicts here
	# //// at the next upstream merge — resolve by taking OUR side.
	"webshop.webshop.utils.portal.update_debtors_account",
	"webshop.webshop.shopping_cart.utils.set_cart_count",
]

# //// Neoffice — added. Our shops are built with Builder, whose pages replaced
# //// the upstream /navbar and /footer routes, and our listing lives at
# //// /all-products; without these the old upstream URLs (still in customers'
# //// bookmarks and in Google's index) 404ed instead of landing on the shop.
# //// `/home` is deliberately NOT here any more (15.12.2026): a rule that sends it to the shop sends everybody there,
# //// colleagues included, and hid the address from the desk's home (« Mon espace »). The Neoffice theme answers it
# //// by who asks (neoffice_theme/my_home.py): a colleague's desk, a customer's or a visitor's site. Do not bring the
# //// rule back; the contract row of NEOFFICE_FORK_MARKERS.md refuses it.
website_redirects = [
	{"source": "/homepage", "target": "/"},
	{"source": "/navbar", "target": "/"},
	{"source": "/footer", "target": "/"},
	{"source": "/all-item-groups", "target": "/all-products"},
	# //// Neoffice — « Addresses » of the customer's account (ERPNext's portal menu) opens Frappe's web form
	# //// list, which shows a portal customer only the addresses they created themselves: « Nothing to
	# //// show » for a customer whose addresses the shop or the office made. The shop's address book
	# //// (/my-addresses) lists every address of the customer (maintenance#1032).
	{"source": "/addresses", "target": "/my-addresses"},
	# //// Neoffice — the account's pages had underscores in their addresses and the rest of the site hyphens
	# //// (2026-10-25): the English hyphenated address serves the page (website_route_rules below), and the
	# //// old one leads to it for good. Nothing sends a query string to these three.
	{"source": "/my_addresses", "target": "/my-addresses", "redirect_http_status": 301},
	{"source": "/gift_cards", "target": "/gift-cards", "redirect_http_status": 301},
	{"source": "/loyalty_points", "target": "/loyalty-points", "redirect_http_status": 301},
]

# //// Neoffice — the account pages of the shop stay open while the website is in maintenance (Website Profile
# //// maintenance_mode, an instance without a showcase site; the shop's own veil reads the same list): the address book
# //// that ERPNext's /addresses leads to, and the old addresses of the account's pages. The rest of the account is the
# //// portal menu, open by itself; the shop's pages close. Read by frappe/website/path_resolver.py
# //// (website_route_stays_open, neoffice-maintenance#2171).
website_maintenance_open_routes = ["my-addresses", "my_addresses", "gift_cards", "loyalty_points"]

update_website_context = [
	"webshop.webshop.shopping_cart.utils.update_website_context",
	# //// Neoffice — added with the shop maintenance mode (deb34ad632, 2025-06-19
	# //// "Feat. maintenance mode"): the veil has to be injected into EVERY web
	# //// page's context, not only the /maintenance route, otherwise a visitor
	# //// already deep in the shop kept browsing it while it was closed.
	"webshop.webshop.maintenance_context.inject_maintenance_css",
	# //// Neoffice — SEO (2026-09-24, #691): a default robots.txt when nobody wrote one (Frappe
	# //// served an empty file), and "noindex" on the pages a searcher has nothing to do with.
	"webshop.webshop.seo.meta.update_website_context",
]

# //// Neoffice — SEO (2026-09-24, #691 lot 1): the shop's share of the Organization that the site
# //// chrome declares on the home page (builder/site_graph.py): an OnlineStore, its return window
# //// and its free delivery, which every offer of the product pages points at by @id.
site_organization = ["webshop.webshop.seo.jsonld.site_organization"]

# Scheduled Tasks
scheduler_events = {
	"daily": [
		# //// Neoffice — nightly purge of old shop-assistant conversations, except the escalated ones (84412d0bec "feat(assistant): rapport d'usage, purge de nuit, conversations sur la fiche client")
		"webshop.webshop.assistant.api.purge_old_conversations",
		"webshop.webshop.assistant.usage.flush_finished_days",
		# //// Neoffice — anonymised samples (lot E of the 2026-10-30 audit): does nothing while the merchant's switch is off, which is its default
		"webshop.webshop.assistant.samples.daily",
		"webshop.webshop.utils.frequently_bought_together.calculate_frequently_bought_together",
		# //// Neoffice — each site's Google Merchant Center feed, written for Google's daily fetch (#691 lot 3)
		"webshop.webshop.seo.feeds.google.generate_feeds",
		# //// Neoffice — the reseller's catalogues kept 30 days, and the ones whose worker is gone closed (catalogue/jobs.py)
		"webshop.webshop.catalogue.jobs.purge",
	],
	# //// Neoffice — the assistant (lot D of the 2026-10-30 audit): each night the finished days' counters go to their row, and each week the questions it could not answer go to the team (that mail is off until the merchant switches it on)
	"weekly": ["webshop.webshop.assistant.unanswered.weekly_digest"],
	# //// Neoffice — every product's SEO score, and the day's figures of each site for the workspace's
	# //// charts (seo/score.py, #691 plan note 20): a pass over the catalogue, in the long queue
	"daily_long": [
		"webshop.webshop.seo.score.refresh_all",
		# //// Neoffice — the resellers' product feeds that are being read, written again for the day (catalogue/feed.py)
		"webshop.webshop.catalogue.feed.refresh_all",
	],
	# //// Neoffice — abandoned carts: one look per hour at the carts left behind
	"hourly": [
		# //// Neoffice — the day's counters of the shop assistant, written to their row every hour: `bench clear-cache` empties Redis and every update runs it (lot D of the 2026-10-30 audit)
		"webshop.webshop.assistant.usage.hourly",
		"webshop.webshop.utils.abandoned_carts.send_abandoned_cart_reminders",
		# //// Neoffice — the placeholder orders a card payment never came for (shopping_cart/pending_order.py)
		"webshop.webshop.shopping_cart.pending_order.release_stale",
	],
	# //// Neoffice — purchase follow-ups go out in the morning, not at midnight
	# //// Neoffice — every ten minutes, what IndexNow should hear of (seo/indexnow.py, #691 lot 4)
	"cron": {
		"15 8 * * *": ["webshop.webshop.utils.follow_ups.send_due_follow_ups"],
		"*/10 * * * *": ["webshop.webshop.seo.indexnow.submit_queue"],
	},
	# //// Neoffice — the store's public holidays: one look a month is enough to
	# //// have next year's in the list well before December, and a provider that is
	# //// down simply leaves the list alone until the next run.
	"monthly": ["webshop.webshop.utils.holidays.top_up_holidays"],
}

# //// Neoffice — follow-ups and cart reminders show under the customer's
# //// connections, next to its orders.
override_doctype_dashboards = {
	"Customer": "webshop.webshop.utils.follow_ups.customer_dashboard",
	"Sales Order": "webshop.webshop.utils.follow_ups.sales_order_dashboard",
	"Sales Invoice": "webshop.webshop.utils.follow_ups.sales_invoice_dashboard",
	"Quotation": "webshop.webshop.utils.follow_ups.quotation_dashboard",
}

# //// Neoffice — the customer's gift cards page (/gift-cards) in the account's menu: the
# //// page existed with no link to it anywhere (2026-09-13). A shop without gift cards, or without
# //// loyalty points, does not offer the entry (utils/account_menu.py), whatever the row says.
# //// The loyalty entry was only ever created by a patch that ran once, when the setting was off.
standard_portal_menu_items = [
	{"title": "Gift cards", "route": "/gift-cards", "reference_doctype": "Coupon Code", "role": "Customer"},
	{"title": "Loyalty", "route": "/loyalty-points", "reference_doctype": "Loyalty Program", "role": "Customer"},
	# //// Neoffice — the reseller's brand page (2026-10-30). Only the customers of the groups the shop
	# //// allowed see the entry (utils/account_menu.py), whatever the row says.
	{"title": "Brand", "route": "/my-brand", "reference_doctype": "Reseller Catalogue Profile", "role": "Customer"},
	# //// Neoffice — the reseller's catalogues page (2026-10-31), offered like the brand page.
	{"title": "Catalogues", "route": "/my-catalogues", "reference_doctype": "Reseller Catalogue", "role": "Customer"},
	# //// Neoffice — the reseller's integration page, where the partner API is asked for (2026-11-01), offered like the catalogues.
	{"title": "Integration", "route": "/my-integration", "reference_doctype": "Partner API Access", "role": "Customer"},
]

# //// Neoffice — added (2026-09-22). A reminder about an abandoned cart is a trace,
# //// not a value: it must never stop the cart it talks about from being deleted.
# ////
# //// Frappe refuses to delete a document another one links to, and `update_cart`
# //// deletes the quotation when its last line goes — so a customer who had received
# //// a reminder got a 417 on the cross of their last line and could never empty
# //// their cart. That was patched once inside update_cart (b8160bb709), by deleting
# //// the reminders in the rescue branch; but the guard only covered that one code
# //// path, and only after a first failed delete. The hook is the framework's own
# //// answer — `check_if_doc_is_linked` and `check_if_doc_is_dynamically_linked` both
# //// skip these doctypes on a delete — and it is where frappe itself puts
# //// Communication, ToDo, Activity Log, File and Version, for the same reason.
# ////
# //// Payment Request is deliberately NOT here: a request that was PAID means money
# //// moved, and that link must keep holding. `_release_unsuccessful_payment_requests`
# //// releases only the ones that never succeeded.
ignore_links_on_delete = ["Abandoned Cart Reminder"]

website_generators = ["Website Item", "Item Group"]

# //// Neoffice — the shop's kinds of link for the site's menus (the builder's Site Menu)
site_menu_link_types = ["webshop.site_menu_links.kinds"]

# //// Neoffice — the terms a buyer accepts at the checkout are the ones the site shows (builder, site editor)
site_sales_terms = ["webshop.site_sales_terms.sales_terms"]

override_doctype_class = {
	# //// Neoffice — the three upstream entries are unchanged apart from the
	# //// 4-spaces-to-tabs re-indentation (see on_session_creation above).
	"Payment Request": "webshop.webshop.doctype.override_doctype.payment_request.PaymentRequest",
	"Item Group": "webshop.webshop.doctype.override_doctype.item_group.WebshopItemGroup",
	"Item": "webshop.webshop.doctype.override_doctype.item.WebshopItem",
	# //// Neoffice — added: a webshop order that is paid must end as an INVOICE,
	# //// not stop at the Sales Order (536741147b, 2026-07-27 "facturer la
	# //// commande payée au lieu de s'arrêter à la commande client").
	"Sales Invoice": "webshop.webshop.doctype.override_doctype.sales_invoice.SalesInvoice",
	# //// Neoffice — the two types are Commera's since 2026-12-24: the webshop's page and rules extend its classes
	"Website Item": "webshop.webshop.doctype.website_item.website_item.WebsiteItem",
	"Webshop Settings": "webshop.webshop.doctype.webshop_settings.webshop_settings.WebshopSettings",
}

doctype_js = {
	"Item": "public/js/override/item.js",
	# //// Neoffice — added: the cross-sell / order-bump offers are configured from
	# //// the Item Group and Brand forms (8c29208cca, 2026-09-03 "offres croisées
	# //// et order bump, portés par une Pricing Rule générée"), and the gift-card
	# //// Coupon Code form gets its own script (23c0ae97d9, 2025-02-11).
	# //// Neoffice — and the Search engines fields' Google preview (seo_preview.js, #691 lot 6),
	# //// on these two and on Website Item
	"Item Group": ["public/js/override/cross_sell_trigger.js", "public/js/override/seo_preview.js"],
	"Brand": ["public/js/override/cross_sell_trigger.js", "public/js/override/seo_preview.js"],
	"Website Item": "public/js/override/seo_preview.js",
	"Webshop Settings": "public/js/override/webshop_settings.js",  # //// Neoffice — the type is Commera's
	"Homepage": "public/js/override/homepage.js",
	"Coupon Code": "public/js/coupon_code.js",
	# //// Neoffice — added: "Payment received" on a request the shop raised for a
	# //// transfer. ERPNext's own "Set as Paid" fails on those — the order is held
	# //// until the money is in, and a held order cannot be invoiced.
	"Payment Request": "public/js/override/payment_request.js",
	# //// Neoffice — added: a bank-transfer order is driven from the order itself —
	# //// raise the request, print it (the QR is inside), book the money.
	"Sales Order": "public/js/override/sales_order.js",
}

doc_events = {
	# //// Neoffice — a product or a category whose route changes leaves a 301 behind it
	# //// (2026-09-24, #691, D26): Frappe keeps no history of routes, the old address died.
	"Website Item": {
		# //// Neoffice — and IndexNow hears of it (seo/indexnow.py, #691 lot 4), when switched on;
		# //// its pictures get their WebP copies in the background (utils/renditions.py, lot 5)
		"on_update": [
			"webshop.webshop.seo.redirects.remember_old_route",
			"webshop.webshop.seo.indexnow.queue_website_item",
			"webshop.webshop.utils.renditions.on_website_item_update",
		],
		"on_trash": ["webshop.webshop.seo.indexnow.queue_website_item"],
	},
	# //// Neoffice — a deleted picture takes its WebP copies with it (utils/renditions.py, #691 lot 5)
	"File": {
		"on_trash": ["webshop.webshop.utils.renditions.on_file_trash"],
	},
	"Item Group": {
		"on_update": ["webshop.webshop.seo.redirects.remember_old_route"],
	},
	"Item": {
		"on_update": [
			"webshop.webshop.crud_events.item.update_website_item.execute",
			"webshop.webshop.crud_events.item.invalidate_item_variants_cache.execute",
		],
		"before_rename": [
			"webshop.webshop.crud_events.item.validate_duplicate_website_item.execute",
		],
		"after_rename": [
			"webshop.webshop.crud_events.item.invalidate_item_variants_cache.execute",
		],
		# //// Neoffice — an Item deleted by force leaves no published product page behind (neoffice-maintenance#2670)
		"after_delete": [
			"webshop.webshop.crud_events.item.unpublish_website_item.execute",
		],
	},
	# //// Neoffice — two customers merged keep one brand and one access to the partner API (catalogue/merged_customers.py)
	"Customer": {
		"before_rename": "webshop.webshop.catalogue.merged_customers.set_records_aside",
		"after_rename": "webshop.webshop.catalogue.merged_customers.join_records",
	},
	# //// Neoffice — an access to the partner API goes on without a deleted buyer (catalogue/merged_customers.py)
	"User": {"after_delete": "webshop.webshop.catalogue.merged_customers.forget_buyer"},
	"Product Bundle": {
		"on_update": [
			"webshop.webshop.crud_events.product_bundle.invalidate_bundle_cache.execute",
		],
	},
	"Sales Taxes and Charges Template": {
		"on_update": [
			"webshop.webshop.doctype.webshop_settings.webshop_settings.validate_cart_settings",
		],
	},
	"Quotation": {
		"validate": [
			"webshop.webshop.crud_events.quotation.validate_shopping_cart_items.execute",
		],
		# //// Neoffice — a cart quotation that is deleted or cancelled drops the loyalty-point entries it took (cart.remove_quotation_loyalty_points); upstream hooks Quotation on validate only
		"on_trash": "webshop.webshop.shopping_cart.cart.remove_quotation_loyalty_points",
		"on_cancel": "webshop.webshop.shopping_cart.cart.remove_quotation_loyalty_points"
	},
	"Price List": {
		"validate": ["webshop.webshop.crud_events.price_list.check_impact_on_cart.execute"],
	},
	"Tax Rule": {
		"validate": [
			"webshop.webshop.crud_events.tax_rule.validate_use_for_cart.execute",
		],
	},
	# //// Neoffice — multi-warehouse: Sales Order lines sourced from a supplier
	# //// warehouse prepare a draft Purchase Order of their own (one per order and
	# //// supplier, the order in its Reference; drafts are merged by hand when the
	# //// shop wants one) or a Material Request. Shop and desk orders alike since
	# //// 2026-11-09. Gated inside on Webshop Settings (enable_multi_warehouse +
	# //// enable_supplier_procurement); never raises into the submit.
	# //// The feature's doctype fields are ours too: Webshop Settings
	# //// "multi_warehouse_section" (+ its warehouse source table) and Website
	# //// Item "warehouse_sources_mode". Their help texts used to start with
	# //// this marker, which the desk then displayed to users: the marker
	# //// lives here, the descriptions are plain user text (translated).
	"Sales Order": {
		# //// Neoffice — a placeholder order (a card payment in progress, pending_order.py) is no order: nobody submits it.
		"before_submit": ["webshop.webshop.shopping_cart.pending_order.refuse_submit"],
		"on_submit": [
			"webshop.webshop.multi_warehouse.procurement.process_sales_order",
			# //// Neoffice — purchase follow-ups enrol the customer; a cart
			# //// that became an order stops being "abandoned".
			"webshop.webshop.utils.follow_ups.enroll_from_sales_order",
			"webshop.webshop.utils.abandoned_carts.mark_converted",
			# //// Neoffice — second-hand: a used unit an order holds is sold (see on_cancel).
			"webshop.webshop.utils.used_items.on_sales_order_change",
		],
		"on_cancel": [
			# //// Neoffice — a card is now debited in place, for what an order spent: cancelling gives it back.
			"webshop.webshop.shopping_cart.cart.give_gift_card_back",
			"webshop.webshop.utils.follow_ups.on_cancel",
			# //// Neoffice — second-hand: submitting and cancelling an order recompute
			# //// Website Item.sold of the used units it holds (utils/used_items.py).
			"webshop.webshop.utils.used_items.on_sales_order_change",
		],
		# //// Neoffice — an order held until its account's address is confirmed stops being ours
		# //// to release once it leaves On Hold otherwise (auth/confirmation.py, #691 D-9)
		"on_change": ["webshop.webshop.auth.confirmation.on_sales_order_change"],
	},
	# //// Neoffice — multi-warehouse: ERPNext reserves the received goods for
	# //// the customer order on its own (Stock Settings); this only writes the
	# //// timeline comment on the Sales Order so the seller side sees it.
	"Purchase Receipt": {
		"on_submit": [
			"webshop.webshop.multi_warehouse.procurement.notify_sales_orders_on_receipt",
		],
	},
	"Sales Invoice": {
		# //// Neoffice — an invoice made from an order paid in part by a gift card takes the card's journal entry as its advance (#2639)
		"before_validate": "webshop.webshop.shopping_cart.gift_card_payment.pull_the_card_into_the_invoice",
		"validate": "webshop.webshop.crud_events.sales_invoice.validate",
		"on_submit": [
			"webshop.webshop.crud_events.sales_invoice.on_submit",
			"webshop.webshop.utils.follow_ups.enroll_from_sales_invoice",
			# //// Neoffice — multi-warehouse: an invoice typed without an order, whose lines come
			# //// from a supplier warehouse, gets its own draft Purchase Order like an order does.
			"webshop.webshop.multi_warehouse.procurement.process_sales_invoice",
			# //// Neoffice — a credit note that takes back the sale of a gift card takes the card back too (#2816)
			"webshop.webshop.shopping_cart.gift_card_sale.on_submit",
		],
		"on_cancel": [
			"webshop.webshop.utils.follow_ups.on_cancel",
			# //// Neoffice — the gift cards a sale created go with it: a cancelled sale takes them back, a cancelled
			# //// credit note gives back the ones it had taken (#2816, as the till does since #2725)
			"webshop.webshop.shopping_cart.gift_card_sale.on_cancel",
		],
		"on_update": [
			"webshop.webshop.shopping_cart.cart.create_gift_cards_from_invoice"
		]
	},
	"Payment Entry": {
		"on_submit": ["webshop.webshop.shopping_cart.cart.check_gift_cards_from_payment"]
	},
	# //// Neoffice — the journal entry that books what a gift card paid of an order: cancelled, alone or with its order, it gives the card its balance back (#2639)
	"Journal Entry": {
		"on_cancel": ["webshop.webshop.shopping_cart.gift_card_payment.give_the_card_back"],
	},
	# //// Neoffice — second-hand (2026-09-14): a used unit is one of a kind, so the stock ledger
	# //// decides whether it is still in the catalogue (Website Item.sold, utils/used_items.py).
	# //// Only second-hand items are looked at; ordinary movements return at once.
	"Stock Ledger Entry": {
		# //// Neoffice — IndexNow hears of a product that ran out or came back (seo/indexnow.py, #691 lot 4)
		"on_submit": ["webshop.webshop.utils.used_items.on_stock_ledger_entry", "webshop.webshop.seo.indexnow.on_stock_ledger_entry"],
	},
	# //// Neoffice — second-hand (2026-09-14): the ledger entry's hook only remembers the used
	# //// units a voucher moves, because ERPNext updates the bins after it; the voucher's own
	# //// on_submit / on_cancel (any doctype that writes stock) recomputes their `sold` flag.
	# //// Returns at once when nothing second-hand moved.
	"*": {
		# //// Neoffice — and IndexNow's check of what a voucher moved, in the background (seo/indexnow.py)
		"on_submit": ["webshop.webshop.utils.used_items.refresh_moved_used_units", "webshop.webshop.seo.indexnow.check_moved_items"],
		"on_cancel": ["webshop.webshop.utils.used_items.refresh_moved_used_units", "webshop.webshop.seo.indexnow.check_moved_items"],
	},
	"Pricing Rule": {
		"on_update": "webshop.webshop.crud_events.pricing_rule.invalidate_discount_cache.execute",
		"after_insert": "webshop.webshop.crud_events.pricing_rule.invalidate_discount_cache.execute",
		"on_trash": "webshop.webshop.crud_events.pricing_rule.invalidate_discount_cache.execute",
	},
	"Item Price": {
		# //// Neoffice — a selling price changed: IndexNow hears of the pages (seo/indexnow.py, #691 lot 4)
		"on_update": ["webshop.webshop.crud_events.item_price.invalidate_price_cache.execute", "webshop.webshop.seo.indexnow.queue_item_price"],
		"after_insert": ["webshop.webshop.crud_events.item_price.invalidate_price_cache.execute", "webshop.webshop.seo.indexnow.queue_item_price"],
		"on_trash": ["webshop.webshop.crud_events.item_price.invalidate_price_cache.execute", "webshop.webshop.seo.indexnow.queue_item_price"],
	},
}

has_website_permission = {
	"Website Item": "webshop.webshop.doctype.website_item.website_item.has_website_permission_for_website_item",
	"Item Group": "webshop.webshop.doctype.website_item.website_item.has_website_permission_for_item_group",
}

# //// Neoffice — everything below is added; upstream's hooks.py ends at
# //// has_website_permission. ▼▼▼
# ////   · website_route_rules: the PSPs (Stripe, Wallee, TWINT, Payrexx, PayPal)
# ////     call back one fixed public URL; upstream has no such entry point
# ////     (f3f669f6f3, 2025-02-11 "move PayPal payment handling to a dedicated
# ////     module", then 7edfb905be / 77e7ed3c19 for the other gateways).
# ////   · page_renderer: the maintenance veil must beat the website router for
# ////     EVERY route, which only a page renderer can do (deb34ad632, 2025-06-19).
# ////   · jinja.methods: helpers our Builder-built templates call directly
# ////     (cart drawer, carousels, wishlist) — upstream templates need none.
website_route_rules = [
	{"from_route": "/api/payment/callback", "to_route": "webshop.controllers.payment_handler.payment_callback"},
	# //// Neoffice — a brand's page (#691 lot 2): /brands/<slug> renders www/brand with its slug.
	{"from_route": "/brands/<brand_slug>", "to_route": "brand"},
	# //// Neoffice — /sitemap.xml IS the sitemap index (#691 D9), whichever app ships a www/sitemap.xml of its own
	# //// (neoffice-maintenance#2062). frappe, webshop and builder each do; the last installed wins the page lookup, and on
	# //// an instance where builder comes after webshop /sitemap.xml answered builder's flat list: every Builder page of every
	# //// site of the instance on every domain, and none of the alternates of a language. A route rule beats the lookup.
	{"from_route": "/sitemap.xml", "to_route": "sitemap_index.xml"},
	# //// Neoffice — the account's pages at English hyphenated addresses (2026-10-25); the files keep their names
	{"from_route": "/my-addresses", "to_route": "my_addresses"},
	{"from_route": "/gift-cards", "to_route": "gift_cards"},
	{"from_route": "/loyalty-points", "to_route": "loyalty_points"},
	# //// Neoffice — the shop's pages at English hyphenated addresses too (2026-10-25, maintenance#1862); the
	# //// files keep their names (a module has no hyphen, and the checkout's code and its tests import them).
	# //// The old addresses lead here with their query string (neoffice_theme.renamed_routes): a payment
	# //// comes back to /thank-you?sales_order=…, so website_redirects, which drops the query, would not do.
	{"from_route": "/thank-you", "to_route": "thank_you"},
	{"from_route": "/checkout-b2b", "to_route": "checkout_b2b"},
	{"from_route": "/customer-reviews", "to_route": "customer_reviews"},
	{"from_route": "/terms-and-conditions", "to_route": "cgv"},
]

page_renderer = [
	"webshop.webshop.page_renderers.maintenance_renderer.MaintenancePageRenderer",
	# //// Neoffice — each site's Google Merchant Center feed, /feeds/google.xml (#691 lot 3)
	"webshop.webshop.seo.feeds.google.FeedRenderer",
	# //// Neoffice — a reseller's product feed, /feeds/reseller/<token>/products.csv (reseller catalogue, lot 3)
	"webshop.webshop.catalogue.feed.FeedRenderer",
	# //// Neoffice — a finished catalogue shown through a link that expires, /shared-catalogue/<secret> (reseller catalogue, lot 5d)
	"webshop.webshop.catalogue.share.ShareRenderer",
	# //// Neoffice — the partner API, /partner/v1/... (reseller catalogue, lot 4): a key opens it, no session does
	"webshop.webshop.partner_api.renderer.PartnerApiRenderer",
	# //// Neoffice — the IndexNow key at each site's root, /<key>.txt (#691 lot 4)
	"webshop.webshop.seo.indexnow.KeyRenderer",
	# //// Neoffice — /llms.txt, the shop's card for language models (#691 lot 4)
	"webshop.webshop.seo.llms.LlmsTxtRenderer",
	# //// Neoffice — a picture's WebP copy nobody has written yet, /files/wsr/… (#691 lot 5)
	"webshop.webshop.utils.renditions.RenditionRenderer",
]

jinja = {
	"methods": [
		# //// Neoffice — the helpers of utils.py by name. The module path made every function of the file a
		# //// template global, get_gateway_configuration included: a file reader for whoever writes a Web Page. No
		# //// template of the apps and none stored on a site calls that one, so it is not listed.
		"webshop.webshop.utils.utils.format_currency_value",
		"webshop.webshop.utils.utils.webshop_fmt_money",
		"webshop.webshop.utils.utils.description_excerpt",
		"webshop.webshop.utils.utils.get_user_header_info",
		"webshop.webshop.utils.utils.get_user_avatar_html",
		"webshop.webshop.utils.utils.get_first_name",
		"webshop.webshop.utils.cart_helpers.get_cart_data",
        "webshop.webshop.utils.product_carousel_helper.get_carousel_items",
        "webshop.webshop.utils.product_carousel_helper.render_product_carousel",
        "webshop.webshop.utils.brand_carousel_helper.get_brands_with_product_count",
        "webshop.webshop.utils.wishlist_helper.get_wishlist_data",
        # //// Neoffice — lets templates/includes/opening_hours.html fill itself where
        # //// no controller passes `hours` (a Builder page, the site footer, a page
        # //// generated by Nora). See webshop_opening_hours().
        "webshop.webshop.utils.store_hours.webshop_opening_hours",
        "webshop.webshop.utils.store_hours.opening_hours_css",
        # //// Neoffice — the block's script, printed by the include once per request: a page served from
        # //// Frappe's page cache kept the state written on the server (see store_hours.opening_hours_js)
        "webshop.webshop.utils.store_hours.opening_hours_js",
        # //// Neoffice — a component included in a Builder page carries its own
        # //// stylesheet, once per request (utils/assets.py). The carousels use it.
        "webshop.webshop.utils.assets.webshop_component_css",
        # //// Neoffice — street + house number composed by ONE rule (utils/address.py).
        # //// The two templates that print an address did it inline, each with its own
        # //// concatenation; erpnextswiss owns the rule and this delegates to it where
        # //// that app is installed.
        "webshop.webshop.utils.address.street_line",
        # //// Neoffice — absolute addresses on the domain of the site being browsed, for the
        # //// breadcrumb's JSON-LD (2026-09-24, #691): get_url answers the instance's host_name.
        "webshop.webshop.seo.site.webshop_site_url",
        # //// Neoffice — srcset, sizes, width and height of a picture (utils/renditions.py, #691 lot 5)
        "webshop.webshop.utils.renditions.webshop_picture",
        # //// Neoffice — {brand: "/brands/<slug>"} for the brands that have a page (#691 lot 2):
        # //// the product page, the brand carousel and the category page link a brand there.
        "webshop.webshop.product_data_engine.brand_pages.brand_page_routes",
        # //// Neoffice — the name of an item group or a brand as the visitor reads it: its translation
        # //// of content, then the interface's, then the name (utils/localized.py, multilingual lot 14).
        # //// The shop printed these through _() alone, so an added language never reached them.
        "webshop.webshop.utils.localized.webshop_label",
		# //// Neoffice — the first two items of a document and how many more it has, for the card of the customer's lists
		# //// (templates/includes/transaction_row.html, 18.12.2026). It answers only for the documents the session may read.
		"webshop.webshop.utils.portal_rows.row_lines",
	]
}