# //// Neoffice — the engine moved to Commera (commera/multi_warehouse/procurement.py, 2026-12-23).
# //// This path stays so that every hook string, desk method path (website_item_list.js), import and mock
# //// that still names it lands on the one copy: the module IS Commera's module (the same object), not a
# //// copy of its names. To remove with the last caller of the old path, when webshop leaves.

import sys  # //// Neoffice — see the note above

# //// Neoffice — hooks.py names this path on the submit of an order, an invoice and a receipt: without the app on the bench,
# //// they must still be submitted (webshop/without_commera.py).
try:
	from commera.multi_warehouse import procurement as engine_module
except ModuleNotFoundError as error:
	from webshop.webshop.without_commera import get_skipped_hook

	process_sales_order = process_sales_invoice = get_skipped_hook(
		error, "the purchase of what a supplier delivers"
	)
	notify_sales_orders_on_receipt = get_skipped_hook(error, "the note of a receipt on its orders")
else:
	sys.modules[__name__] = engine_module  # //// Neoffice — this path IS that module from now on
