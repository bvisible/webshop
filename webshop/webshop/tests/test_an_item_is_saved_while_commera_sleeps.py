# //// Neoffice — added file (no upstream equivalent)
"""Commera is on every bench, asleep where the site has not switched it on, and the webshop's Item hooks run its code:
an item is saved, renamed on its page, disabled and deleted there as before."""

from unittest.mock import patch

import frappe
from commera.dormant import ACTIVE_KEY, is_active
from frappe.tests.utils import FrappeTestCase


class TestAnItemIsSavedWhileCommeraSleeps(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		asleep = patch.dict(frappe.local.conf, {ACTIVE_KEY: 0})
		asleep.start()
		# The hooks are cached: read again asleep, then again as the site is.
		frappe.clear_cache()
		self.addCleanup(frappe.clear_cache)
		self.addCleanup(asleep.stop)
		self.assertFalse(is_active())

	def make_item(self):
		code = f"ZZ-ASLEEP-{frappe.generate_hash(length=8)}"
		return frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": "Lamp",
				"item_group": frappe.db.get_value("Item Group", {"is_group": 0}),
				"stock_uom": "Nos",
				"is_stock_item": 0,
			}
		).insert()

	def put_online(self, item):
		from webshop.webshop.doctype.website_item.website_item import make_website_item

		return make_website_item(item)[0]

	def test_an_item_with_no_page_is_saved(self):
		item = self.make_item()
		item.item_name = "Desk lamp"
		item.save()
		self.assertEqual(frappe.db.get_value("Item", item.name, "item_name"), "Desk lamp")

	def test_the_page_follows_its_item(self):
		item = self.make_item()
		page = self.put_online(item)
		item.reload()

		item.item_name = "Desk lamp"
		item.save()
		self.assertEqual(
			frappe.db.get_value("Website Item", page, ["item_name", "published"]), ("Desk lamp", 1)
		)

		item.disabled = 1
		item.save()
		self.assertEqual(frappe.db.get_value("Website Item", page, "published"), 0)

	def test_an_item_deleted_by_force_leaves_no_page_on_sale(self):
		item = self.make_item()
		page = self.put_online(item)
		frappe.delete_doc("Item", item.name, force=True)
		self.assertEqual(frappe.db.get_value("Website Item", page, "published"), 0)
