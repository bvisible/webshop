# //// Neoffice — added file (no upstream equivalent). A buyer the merchant takes off a customer's portal users is no
# //// buyer of it any more in the shop either: the cart found the customer again by the contact that still names them,
# //// and gave back its prices and its addresses.

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.tests.roles import as_role
from frappe.tests.utils import FrappeTestCase

from webshop.webshop.shopping_cart import cart

BUYER = "taken-off-buyer@yopmail.com"
CUSTOMER = "_Test Customer With A Buyer Taken Off"
SUPPLIER = "_Test Supplier With A Buyer Taken Off"
FIELD = "neo_portal_taken_back"


class TestABuyerTakenOffACustomer(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not frappe.get_meta("Customer").has_field(FIELD):  # the theme's: this site has no theme
			create_custom_fields({"Customer": [{"fieldname": FIELD, "fieldtype": "Small Text", "label": "Taken off"}]})
			cls.addClassCleanup(frappe.delete_doc, "Custom Field", f"Customer-{FIELD}", force=True)

	def setUp(self):
		self.forget()
		self.open_the_shop()
		frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": CUSTOMER,
				"customer_type": "Company",
				"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}, "name"),
			}
		).insert(ignore_permissions=True)

	def tearDown(self):
		self.forget()

	def open_the_shop(self):
		"""A closed one sends the buyer to /contact and makes no customer."""
		group = frappe.db.get_value("Customer Group", {"is_group": 0}, "name")
		opened = {"enabled": 1, "enable_checkout": 0, "guest_customer": None, "default_customer_group": group}
		as_it_was = {field: frappe.db.get_single_value("Webshop Settings", field) for field in opened}
		self.keep_in_the_settings(opened)
		self.addCleanup(self.keep_in_the_settings, as_it_was)

	def keep_in_the_settings(self, values: dict):
		for field, value in values.items():
			frappe.db.set_single_value("Webshop Settings", field, value)
		frappe.clear_document_cache("Webshop Settings", "Webshop Settings")

	def forget(self):
		frappe.set_user("Administrator")
		customers = frappe.get_all("Portal User", {"user": BUYER, "parenttype": "Customer"}, pluck="parent")
		for contact in frappe.get_all("Contact Email", {"email_id": BUYER, "parenttype": "Contact"}, pluck="parent"):
			frappe.delete_doc("Contact", contact, force=True, ignore_permissions=True)
		if frappe.db.exists("Supplier", SUPPLIER):
			frappe.delete_doc("Supplier", SUPPLIER, force=True, ignore_permissions=True)
		for customer in {*customers, CUSTOMER}:
			if frappe.db.exists("Customer", customer):
				frappe.delete_doc("Customer", customer, force=True, ignore_permissions=True)

	def get_party_of_the_buyer(self):
		with as_role("portal_customer", email=BUYER, customer=CUSTOMER):
			return cart.get_party().name

	def take_off_the_buyer(self):
		doc = frappe.get_doc("Customer", CUSTOMER)
		doc.set("portal_users", [])
		with as_role("sales_manager"):
			doc.save()
		if "neoffice_theme" in frappe.get_installed_apps():
			self.assertEqual(doc.get(FIELD), BUYER, "the theme writes who was taken off")
		else:
			frappe.db.set_value("Customer", CUSTOMER, FIELD, BUYER)
			frappe.clear_document_cache("Customer", CUSTOMER)

	def test_the_pages_of_the_points_and_of_the_gift_cards_are_no_longer_the_customer_s(self):
		"""The codes of the gift cards are money."""
		from webshop.templates.pages import gift_cards, loyalty_points

		def get_customers_of_the_pages():
			with as_role("portal_customer", email=BUYER, customer=CUSTOMER):
				return {page.get_customer_for_user() for page in (gift_cards, loyalty_points)}

		self.get_party_of_the_buyer()
		self.assertEqual(get_customers_of_the_pages(), {CUSTOMER})
		self.take_off_the_buyer()
		self.assertEqual(get_customers_of_the_pages(), {None})
		own = self.get_party_of_the_buyer()
		self.assertEqual(get_customers_of_the_pages(), {own})

	def test_the_shop_gives_them_a_customer_of_their_own(self):
		self.assertEqual(self.get_party_of_the_buyer(), CUSTOMER)
		self.take_off_the_buyer()

		own = self.get_party_of_the_buyer()
		self.assertNotEqual(own, CUSTOMER)
		self.assertEqual(self.get_party_of_the_buyer(), own)
		self.assertFalse(frappe.db.exists("Portal User", {"parent": CUSTOMER, "user": BUYER}))

	def test_a_company_that_is_also_a_supplier_does_not_open_its_purchases(self):
		"""A portal user of a supplier reads its purchase orders and its invoices."""
		self.assertEqual(self.get_party_of_the_buyer(), CUSTOMER)
		supplier = {"doctype": "Supplier", "supplier_name": SUPPLIER}
		supplier["supplier_group"] = frappe.db.get_value("Supplier Group", {"is_group": 0}, "name")
		supplier = frappe.get_doc(supplier).insert(ignore_permissions=True)
		contact = frappe.db.get_value("Contact Email", {"email_id": BUYER, "parenttype": "Contact"}, "parent")
		contact = frappe.get_doc("Contact", contact)
		contact.append("links", {"link_doctype": "Supplier", "link_name": supplier.name})
		contact.save(ignore_permissions=True)
		self.take_off_the_buyer()

		own = self.get_party_of_the_buyer()
		self.assertTrue(frappe.db.exists("Customer", own))
		self.assertNotEqual(own, CUSTOMER)
		self.assertFalse(frappe.db.exists("Portal User", {"parenttype": "Supplier", "user": BUYER}))

	def test_a_contact_nobody_took_off_is_still_let_in(self):
		frappe.db.set_value("Customer", CUSTOMER, FIELD, "zz-somebody-else@example.com")
		self.assertEqual(self.get_party_of_the_buyer(), CUSTOMER)
