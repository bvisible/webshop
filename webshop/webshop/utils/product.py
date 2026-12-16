import frappe
from erpnext.stock.doctype.batch.batch import get_batch_qty
from erpnext.stock.doctype.warehouse.warehouse import get_child_warehouses
# //// Neoffice — upstream's `from frappe.query_builder.functions import Coalesce` (aabd149727) is not taken: the stock
# //// query below stays our own SQL (reserved quantities, POS invoices not yet consolidated, expired batches; we run
# //// MariaDB only), so nothing here would use it. getdate/nowdate are imported for the expiry adjustment below (batches
# //// past their expiry date must not be sold on the shop).
from frappe.utils import flt, getdate, nowdate


# //// Neoffice — added: goods reserved in a warehouse for an order line that stays on another one (received
# //// from a supplier into the store). Bin.reserved_qty counts that line where it is written, so the store
# //// sold the same units again. Read per Bin row `S` by both quantity queries below.
HELD_FOR_ANOTHER_WAREHOUSE = """IFNULL((
	select sum(E.reserved_qty - E.delivered_qty)
	from `tabStock Reservation Entry` E
	inner join `tabSales Order Item` L on L.name = E.voucher_detail_no
	where E.docstatus = 1 and E.voucher_type = 'Sales Order' and E.status not in ('Delivered', 'Cancelled')
		and E.item_code = S.item_code and E.warehouse = S.warehouse and L.warehouse != E.warehouse
), 0)"""


def get_web_item_qty_in_stock(item_code, item_warehouse_field, warehouse=None):
	in_stock, stock_qty = 0, ""
	# //// Neoffice — upstream unpacks the Item's row: an Item deleted while its Website Item stayed published gave
	# //// None, and the page, card or cart that asked raised a TypeError (neoffice-maintenance#2670). An item that
	# //// does not exist has no stock.
	item_row = frappe.db.get_value("Item", item_code, ["variant_of", "is_stock_item"])
	if not item_row:
		return frappe._dict({"in_stock": 0, "stock_qty": 0, "is_stock_item": 0})
	template_item_code, is_stock_item = item_row

	if not warehouse:
		warehouse = frappe.db.get_value("Website Item", {"item_code": item_code}, item_warehouse_field)

	if not warehouse and template_item_code and template_item_code != item_code:
		warehouse = frappe.db.get_value(
			"Website Item", {"item_code": template_item_code}, item_warehouse_field
		)

	if warehouse and frappe.get_cached_value("Warehouse", warehouse, "is_group") == 1:
		warehouses = get_child_warehouses(warehouse)
	else:
		warehouses = [warehouse] if warehouse else []

	total_stock = 0.0
# //// Neoffice — the stock of a webshop item is computed here for every surface (card,
# //// product page, cart). ▼▼▼ It differs from upstream on three points: reserved
# //// quantities are deducted (S.actual_qty - S.reserved_qty), POS invoices not yet
# //// consolidated are subtracted (17128042fc, 2025-12-05), and expired batches are
# //// removed. A shop selling in store and online oversold otherwise. ▲▲▲

	# Non-stock items are always considered in stock
	if not is_stock_item:
		return frappe._dict(
			{"in_stock": 1, "stock_qty": 0, "is_stock_item": is_stock_item}
		)

	if warehouses:
		# //// Neoffice — see the block above.
		for wh in warehouses:
			# Use actual_qty - reserved_qty to get available stock
			# This excludes:
			# - ordered_qty from Purchase Orders (not yet received)
			# - planned_qty from Work Orders (not yet produced)
			# And properly accounts for:
			# - Physical stock (actual_qty)
			# - Reserved for Sales Orders (reserved_qty)
			# //// Neoffice — reserved quantities deducted (see the block above).
			stock_qty = frappe.db.sql(
				"""
				select (S.actual_qty - S.reserved_qty - """
				+ HELD_FOR_ANOTHER_WAREHOUSE  # //// Neoffice
				+ """) / IFNULL(C.conversion_factor, 1)
				from tabBin S
				inner join `tabItem` I on S.item_code = I.Item_code
				left join `tabUOM Conversion Detail` C on I.sales_uom = C.uom and C.parent = I.Item_code
				where S.item_code=%s and S.warehouse=%s""",
				# //// Neoffice — see the block above.
				(item_code, wh),
			)

			if stock_qty:
				# //// Neoffice — expired batches are taken out of what the shop may promise.
				qty = adjust_qty_for_expired_items(item_code, stock_qty, wh)
				# Subtract POS reserved quantities (unconsolidated POS Invoices)
				# POS reservations are not included in projected_qty
				pos_reserved = get_pos_reserved_qty(item_code, wh)
				qty = max(0, qty - pos_reserved)
				total_stock += qty

		in_stock = (total_stock > 0 and 1) or 0

	return frappe._dict({"in_stock": in_stock, "stock_qty": total_stock, "is_stock_item": is_stock_item})


# //// Neoffice — added: the rule of get_web_item_qty_in_stock for a whole set of items
# //// at once. The quick order draws a matrix of thirty variants; asking thirty
# //// times, three queries each, is what this avoids. The Bin part is one query per
# //// warehouse; the expiry and POS adjustments stay per item, exactly as above.
def get_web_items_qty_in_stock(item_codes, warehouse):
	"""{item_code: available qty} for the stock items among item_codes at warehouse.

	A group warehouse is expanded to its children. Items that are not stock items
	are left out: the caller shows them as unlimited, as the single version does.
	"""
	if not item_codes or not warehouse:
		return {}
	if frappe.get_cached_value("Warehouse", warehouse, "is_group") == 1:
		warehouses = get_child_warehouses(warehouse)
	else:
		warehouses = [warehouse]
	stock_items = frappe.get_all("Item", filters={"name": ["in", list(item_codes)], "is_stock_item": 1}, pluck="name")
	totals = {code: 0.0 for code in stock_items}
	if not stock_items:
		return totals
	for wh in warehouses:
		rows = frappe.db.sql(
			"""
			select S.item_code, (S.actual_qty - S.reserved_qty - """
			+ HELD_FOR_ANOTHER_WAREHOUSE  # //// Neoffice
			+ """) / IFNULL(C.conversion_factor, 1)
			from tabBin S
			inner join `tabItem` I on S.item_code = I.item_code
			left join `tabUOM Conversion Detail` C on I.sales_uom = C.uom and C.parent = I.item_code
			where S.item_code in %s and S.warehouse = %s""",
			(stock_items, wh),
		)
		for item_code, qty in rows:
			qty = adjust_qty_for_expired_items(item_code, [[qty]], wh)
			qty = max(0, flt(qty) - get_pos_reserved_qty(item_code, wh))
			totals[item_code] += qty
	return totals


# //// Neoffice — added helper: the quantity held by POS invoices that are not
# //// consolidated yet. It exists nowhere in ERPNext, and projected_qty does not know
# //// about it (17128042fc, 2025-12-05).
def get_pos_reserved_qty(item_code, warehouse):
	"""
	Get reserved quantity from unconsolidated POS Invoices.
	This prevents overselling when POS and webshop share the same inventory.
	"""
	try:
		from erpnext.accounts.doctype.pos_invoice.pos_invoice import (
			get_pos_reserved_qty as _get_pos_reserved_qty,
		)
		return flt(_get_pos_reserved_qty(item_code, warehouse))
	except ImportError:
		# Fallback if function not available in older ERPNext versions
		return 0.0


def adjust_qty_for_expired_items(item_code, stock_qty, warehouse):
	batches = frappe.get_all("Batch", filters=[{"item": item_code}], fields=["expiry_date", "name"])
	expired_batches = get_expired_batches(batches)
	stock_qty = [list(item) for item in stock_qty]

	for batch in expired_batches:
		if warehouse:
			stock_qty[0][0] = max(0, stock_qty[0][0] - get_batch_qty(batch, warehouse))
		else:
			stock_qty[0][0] = max(0, stock_qty[0][0] - qty_from_all_warehouses(get_batch_qty(batch)))

		if not stock_qty[0][0]:
			break

	return stock_qty[0][0] if stock_qty else 0


def get_expired_batches(batches):
	"""
	:param batches: A list of dict in the form [{'expiry_date': datetime.date(20XX, 1, 1), 'name': 'batch_id'}, ...]
	"""
	return [b.name for b in batches if b.expiry_date and b.expiry_date <= getdate(nowdate())]


def qty_from_all_warehouses(batch_info):
	"""
	:param batch_info: A list of dict in the form [{u'warehouse': u'Stores - I', u'qty': 0.8}, ...]
	"""
	qty = 0
	for batch in batch_info:
		qty = qty + batch.qty

	return qty


def get_non_stock_item_status(item_code, item_warehouse_field):
	# if item is a product bundle, check if its bundle items are in stock
	if frappe.db.exists("Product Bundle", item_code):
		items = frappe.get_doc("Product Bundle", item_code).get_all_children()
		bundle_warehouse = frappe.db.get_value("Website Item", {"item_code": item_code}, item_warehouse_field)
		return all(
			get_web_item_qty_in_stock(d.item_code, item_warehouse_field, bundle_warehouse).in_stock
			for d in items
		)
	else:
		return 1


# //// Neoffice — added: the stock a product card shows, taken out of
# //// ProductQuery.get_stock_availability so the desk reads the same verdict: the
# //// « Out of stock » status of the Website Item list is this function's answer
# //// (neoffice_theme/stock.py, 2026-09-30). One rule for both: an item on backorder
# //// is never counted in stock (its card says « on backorder »); an item kept out of
# //// stock is in stock, unless it is a bundle whose components are not; a stock item
# //// counts its exposed sources when multi-warehouse is on, its website warehouse
# //// otherwise, and nothing when it has none.
def get_web_item_stock_availability(item):
	"""{in_stock, stock_qty} of a website item, as its card on the shop shows it.

	`item` carries item_code, and may carry website_warehouse and on_backorder.
	"""
	availability = frappe._dict({"in_stock": False, "stock_qty": 0})
	if item.get("on_backorder"):
		return availability

	warehouse = item.get("website_warehouse")
	if not frappe.get_cached_value("Item", item.get("item_code"), "is_stock_item"):
		# product bundle case: in stock when its components are
		availability.in_stock = (
			get_non_stock_item_status(item.get("item_code"), "website_warehouse") if warehouse else True
		)
		return availability
	if not warehouse:
		return availability

	# Multi-warehouse: the badge aggregates every exposed source of the item (an item out
	# of store stock but available at the supplier must not read « out of stock » in the
	# grid while its page says otherwise). Feature off or single source: the historical
	# single-warehouse computation.
	from webshop.webshop.multi_warehouse.sources import get_aggregate_stock

	aggregate = get_aggregate_stock(item.get("item_code"))
	if aggregate is not None:
		availability.in_stock = aggregate.in_stock
		availability.stock_qty = aggregate.stock_qty
		return availability

	stock_info = get_web_item_qty_in_stock(item.get("item_code"), "website_warehouse", warehouse)
	availability.in_stock = stock_info.in_stock
	availability.stock_qty = stock_info.stock_qty if stock_info.stock_qty else 0
	return availability
