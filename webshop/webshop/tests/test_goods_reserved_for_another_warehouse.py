# //// Neoffice — added file (no upstream equivalent): goods reserved for a line of another warehouse.
# Its own module so CI runs it: the multi_warehouse suite it borrows its setup from is not in the blocking list.

import frappe
from frappe.tests.roles import as_role
from frappe.utils import add_days, nowdate
from webshop.webshop.utils.product import get_web_item_qty_in_stock, get_web_items_qty_in_stock

from webshop.webshop.multi_warehouse.test_multi_warehouse import (
	CUSTOMER_NAME,
	ITEM,
	TestMultiWarehouseBase,
	get_company,
	store_warehouse,
	supplier_warehouse,
)


class TestReservedForAnotherWarehouse(TestMultiWarehouseBase):
	"""Goods received for a supplier line are reserved in the store while the line stays on the
	supplier's warehouse: the store no longer has them to sell."""

	def setUp(self):
		super().setUp()
		frappe.db.set_single_value("Stock Settings", "enable_stock_reservation", 1)
		self.add_store_stock(5)

	def reserve_in_store(self, line_warehouse, qty):
		sales_order = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"customer": CUSTOMER_NAME,
				"company": get_company(),
				"order_type": "Sales",
				"transaction_date": nowdate(),
				"delivery_date": add_days(nowdate(), 30),
				"items": [
					{
						"item_code": ITEM,
						"qty": qty,
						"rate": 42,
						"warehouse": line_warehouse,
						"delivery_date": add_days(nowdate(), 30),
						"reserve_stock": 1,
					}
				],
			}
		)
		with as_role("sales_user"):
			sales_order.insert()
			sales_order.submit()
			sales_order.create_stock_reservation_entries(
				items_details=[
					{
						"sales_order_item": sales_order.items[0].name,
						"warehouse": store_warehouse(),
						"qty_to_reserve": qty,
					}
				],
				notify=False,
			)

	def store_quantities(self):
		"""The product page's figure and the quick order's: one rule, two queries."""
		return (
			get_web_item_qty_in_stock(ITEM, "website_warehouse", store_warehouse()).stock_qty,
			get_web_items_qty_in_stock([ITEM], store_warehouse())[ITEM],
		)

	def test_goods_reserved_for_a_supplier_line_leave_the_stores_stock(self):
		self.reserve_in_store(supplier_warehouse(), 2)
		self.assertEqual(self.store_quantities(), (3, 3))

	def test_a_store_line_reserved_in_the_store_is_counted_once(self):
		self.reserve_in_store(store_warehouse(), 2)
		self.assertEqual(self.store_quantities(), (3, 3))
