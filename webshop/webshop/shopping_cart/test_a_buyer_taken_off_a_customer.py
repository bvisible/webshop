# //// Neoffice — added file (no upstream equivalent). A buyer the merchant takes off a customer's portal users is no
# //// buyer of it any more in the shop either: the cart found the customer again by the contact that still names them,
# //// and gave back its prices and its addresses.

from unittest import mock

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.tests.roles import as_role, make_persona
from frappe.tests.utils import FrappeTestCase

from webshop.webshop.shopping_cart import cart

BUYER = "taken-off-buyer@yopmail.com"
SECOND = "taken-off-buyer-at-home@yopmail.com"  # the same person: another address of the same contact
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

	def test_they_write_no_review_in_the_name_of_the_customer(self):
		"""The page prints the customer's name, and a badge says the customer bought the article."""
		from webshop.webshop.doctype.item_review.item_review import UnverifiedReviewer, get_customer

		def get_reviewer():
			with as_role("portal_customer", email=BUYER, customer=CUSTOMER):
				return get_customer(silent=True)

		self.get_party_of_the_buyer()  # their first visit makes them a portal user of the customer
		self.assertEqual(get_reviewer(), CUSTOMER)
		self.take_off_the_buyer()
		self.assertIsNone(get_reviewer())
		with (
			as_role("portal_customer", email=BUYER, customer=CUSTOMER),
			self.assertRaises(UnverifiedReviewer),
		):
			get_customer()
		own = self.get_party_of_the_buyer()
		self.assertEqual(get_reviewer(), own)

	def test_the_shop_gives_them_a_customer_of_their_own(self):
		self.assertEqual(self.get_party_of_the_buyer(), CUSTOMER)
		self.take_off_the_buyer()

		own = self.get_party_of_the_buyer()
		self.assertNotEqual(own, CUSTOMER)
		self.assertEqual(self.get_party_of_the_buyer(), own)
		self.assertFalse(frappe.db.exists("Portal User", {"parent": CUSTOMER, "user": BUYER}))

	def test_their_checkout_leaves_the_contact_of_the_customer_alone(self):
		"""With another address on it, that contact no longer said who was taken off, and let them in again."""
		self.get_party_of_the_buyer()
		company_s = frappe.db.get_value("Contact Email", {"email_id": BUYER, "parenttype": "Contact"}, "parent")
		self.take_off_the_buyer()
		own = self.get_party_of_the_buyer()
		later = frappe.utils.add_days(frappe.utils.now_datetime(), 1)  # the office worked on it last: it is the first one found
		for doctype, filters in (("Contact", company_s), ("Contact Email", {"parent": company_s})):
			frappe.db.set_value(
				doctype, filters, {"modified": later, "creation": later}, update_modified=False
			)
		before = frappe.get_doc("Contact", company_s).as_dict()

		new_address = "taken-off-buyer-elsewhere@yopmail.com"
		cart_of_the_buyer = frappe._dict(party_name=own, customer_address=None)
		with (
			as_role(BUYER),
			mock.patch.object(cart, "get_cart_quotation", return_value={"doc": cart_of_the_buyer}),
			mock.patch.object(cart, "save_as_shop"),
			mock.patch.object(frappe.db, "commit"),
		):
			cart.update_party("Zoe Elsewhere", mobile_no="+41 79 555 71 09")
			said = cart.update_contact_info("Zoe", "Elsewhere", email=new_address, phone="+41 79 555 71 09")
			again = cart.get_contact_of_their_own(frappe.get_doc("Contact", company_s), own)
		self.assertTrue(said["success"], said)
		written = frappe.get_doc("Contact", cart_of_the_buyer.contact_person)
		self.assertEqual(again.name, written.name, "one contact of their own, not one more at each checkout")
		self.addCleanup(frappe.delete_doc, "Contact", written.name, force=True, ignore_permissions=True)

		after = frappe.get_doc("Contact", company_s).as_dict()
		for field in ("first_name", "last_name", "phone", "mobile_no", "user"):
			self.assertEqual(after[field], before[field], field)
		self.assertEqual([row.email_id for row in after.email_ids], [row.email_id for row in before.email_ids])
		self.assertNotEqual(written.name, company_s)
		self.assertEqual((written.first_name, written.email_id), ("Zoe", new_address))
		self.assertEqual([link.link_name for link in written.links], [own])

	def test_another_address_of_the_same_person_does_not_bring_them_back(self):
		if "neoffice_theme" not in frappe.get_installed_apps():
			self.skipTest("the theme knows the person by the contact")
		self.get_party_of_the_buyer()
		contact = frappe.db.get_value("Contact Email", {"email_id": BUYER, "parenttype": "Contact"}, "parent")
		contact = frappe.get_doc("Contact", contact)
		contact.append("email_ids", {"email_id": SECOND})
		contact.save(ignore_permissions=True)
		make_persona("portal_customer", email=SECOND)
		self.assertFalse(cart.is_taken_off(CUSTOMER, SECOND))
		self.take_off_the_buyer()

		with as_role(SECOND):
			own = cart.get_party().name
		self.addCleanup(frappe.delete_doc, "Customer", own, force=True, ignore_permissions=True)
		self.assertNotEqual(own, CUSTOMER)
		self.assertFalse(frappe.db.exists("Portal User", {"parent": CUSTOMER, "user": SECOND}))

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
