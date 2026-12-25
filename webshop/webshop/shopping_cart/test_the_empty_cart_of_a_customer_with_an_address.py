# //// Neoffice — added file (no upstream equivalent).
"""A customer with an address and no open cart reads an empty cart, and a cart takes no negative quantity
(maintenance#4063).

Reading the cart of a customer back after an order made a new Quotation in memory, then asked update_cart_address to
write the address on it: that saved a cart with no line, which is deleted as soon as it is saved, and every page of the
shop answered 417.
"""

from contextlib import contextmanager
from unittest import mock

import frappe
from frappe.tests.roles import as_role
from frappe.tests.utils import FrappeTestCase

from webshop.webshop.shopping_cart import cart
from webshop.webshop.tests.utils import ensure_shop_settings, restore_webshop_settings

CUSTOMER = "_T4063 customer"
BUYER = "essais+t4063@neoemail.ch"
ITEM = "_T4063 item"
OTHER_ITEM = "_T4063 other item"


class TestTheEmptyCartOfACustomerWithAnAddress(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		written = ensure_shop_settings()
		if written:
			cls.addClassCleanup(restore_webshop_settings, written)

	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.db.savepoint("empty_cart")
		self.addCleanup(frappe.db.rollback, save_point="empty_cart")
		frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": CUSTOMER,
				"customer_type": "Individual",
				"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}, "name"),
				"territory": frappe.db.get_value("Territory", {"is_group": 0}, "name"),
			}
		).insert(set_name=CUSTOMER)
		self.address = (
			frappe.get_doc(
				{
					"doctype": "Address",
					"address_title": CUSTOMER,
					"address_type": "Billing",
					"address_line1": "Rue de la Gare",
					"city": "Lausanne",
					"pincode": "1003",
					"country": "Switzerland",
					"links": [{"link_doctype": "Customer", "link_name": CUSTOMER}],
				}
			)
			.insert()
			.name
		)

	@contextmanager
	def buyer(self):
		"""The customer's own account. Its first visit commits (get_party gives it its addresses), which would keep this test's
		rows on the site: nothing is committed here."""
		with (
			mock.patch.object(frappe.db, "commit"),
			as_role("portal_customer", email=BUYER, customer=CUSTOMER),
		):
			yield

	def test_the_empty_cart_is_read_with_the_address_and_nothing_is_saved(self):
		with self.buyer():
			context = cart.get_cart_quotation()
			page = frappe.render_template("templates/includes/cart/cart_items.html", context)
		doc = context["doc"]
		self.assertEqual((doc.customer_address, doc.shipping_address_name), (self.address, self.address))
		self.assertEqual([row["name"] for row in context["billing_addresses"]], [self.address])
		self.assertFalse(doc.get("items"))
		self.assertNotIn("data-name", page)
		self.assertEqual(
			frappe.db.count("Quotation", {"party_name": CUSTOMER}), 0, "an empty cart is never saved"
		)

	def test_an_address_the_cart_already_has_stays(self):
		quotation = frappe.new_doc("Quotation")
		quotation.customer_address = "another"
		cart._show_the_address_on_an_unsaved_cart(quotation, frappe._dict(name=self.address, display="shown"))
		self.assertEqual(
			(quotation.customer_address, quotation.shipping_address_name), ("another", self.address)
		)
		self.assertEqual((quotation.address_display, quotation.shipping_address), (None, "shown"))

	def test_a_negative_quantity_never_reaches_the_cart(self):
		"""The cart holds two lines and stays positive: a line at -2 was saved, and lowered what is left to pay."""
		for item_code in (ITEM, OTHER_ITEM):
			frappe.get_doc(
				{"doctype": "Website Item", "name": item_code, "item_code": item_code, "published": 1}
			).db_insert()
		for qty in (-2, "-2"):
			quotation = frappe.new_doc("Quotation")
			quotation.append("items", {"item_code": ITEM, "qty": 1})
			quotation.append("items", {"item_code": OTHER_ITEM, "qty": 5})
			with (
				self.subTest(qty),
				self.buyer(),
				mock.patch.object(cart, "_get_cart_quotation", return_value=quotation),
				mock.patch.object(cart, "apply_cart_settings"),
				mock.patch.object(cart, "set_cart_count"),
				mock.patch.object(cart, "save_as_shop") as saved,
			):
				with self.assertRaises(frappe.ValidationError):
					cart.update_cart(ITEM, qty)
				saved.assert_not_called()
				self.assertEqual([row.qty for row in quotation.items], [1, 5])
