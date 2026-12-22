# Copyright (c) 2015, Frappe Technologies Pvt. Ltd. and Contributors
# License: GNU General Public License v3. See license.txt


import unittest

import frappe
from erpnext.accounts.doctype.tax_rule.tax_rule import ConflictingTaxRule
from frappe.tests import change_settings
from frappe.utils import add_months, cint, get_email_address, nowdate

from webshop.webshop.doctype.website_item.website_item import make_website_item
from webshop.webshop.shopping_cart.cart import (
	_get_cart_quotation,
	get_cart_quotation,
	get_party,
	request_for_quotation,
	update_cart,
)
# //// Neoffice — for setUpClass: the shop's settings come back after this suite
from webshop.webshop.tests.utils import keep_webshop_settings


class TestShoppingCart(unittest.TestCase):
	"""
	Note:
	Shopping Cart == Quotation
	"""

	@classmethod
	def setUpClass(cls):
		# //// Neoffice — this suite sells in ERPNext's test company: the shop's settings come back when it ends (keep_webshop_settings says why)
		keep_webshop_settings(cls)

	def setUp(self):
		frappe.set_user("Administrator")
		self.enable_shopping_cart()
		if not frappe.db.exists("Website Item", {"item_code": "_Test Item"}):
			make_website_item(frappe.get_cached_doc("Item", "_Test Item"))

		if not frappe.db.exists("Website Item", {"item_code": "_Test Item 2"}):
			make_website_item(frappe.get_cached_doc("Item", "_Test Item 2"))

	def tearDown(self):
		frappe.db.rollback()
		frappe.set_user("Administrator")
		self.disable_shopping_cart()

	@classmethod
	def tearDownClass(cls):
		frappe.db.delete("Tax Rule")

	def test_get_cart_new_user(self):
		self.login_as_customer("test_contact_two_customer@example.com", "_Test Contact 2 For _Test Customer")
		create_address_and_contact(
			address_title="_Test Address for Customer 2",
			first_name="_Test Contact for Customer 2",
			email="test_contact_two_customer@example.com",
			customer="_Test Customer 2",
		)
		# test if lead is created and quotation with new lead is fetched
		customer = frappe.get_doc("Customer", "_Test Customer 2")
		quotation = _get_cart_quotation(party=customer)
		self.assertEqual(quotation.quotation_to, "Customer")
		# //// Neoffice — was: the one contact that carries this address. ERPNext 16's test records hold a second one (of _Test Customer),
		# //// and ERPNext links every contact of a portal user's address to their customer: both are contacts of this customer, and the
		# //// cart takes the oldest. What the cart owes is a contact of its customer, at the buyer's address.
		contact = frappe.get_doc("Contact", quotation.contact_person)
		self.assertTrue(contact.has_link("Customer", "_Test Customer 2"))
		self.assertEqual(contact.email_id, "test_contact_two_customer@example.com")
		self.assertEqual(quotation.contact_email, get_email_address())

		return quotation

	def test_get_cart_customer(self, customer="_Test Customer 2"):
		def validate_quotation(customer_name):
			# test if quotation with customer is fetched
			party = frappe.get_doc("Customer", customer_name)
			quotation = _get_cart_quotation(party=party)
			self.assertEqual(quotation.quotation_to, "Customer")
			self.assertEqual(quotation.party_name, customer_name)
			self.assertEqual(quotation.contact_email, get_email_address())
			return quotation

		quotation = validate_quotation(customer)
		return quotation

	def test_add_to_cart(self):
		self.login_as_customer("test_contact_two_customer@example.com", "_Test Contact 2 For _Test Customer")
		create_address_and_contact(
			address_title="_Test Address for Customer 2",
			first_name="_Test Contact for Customer 2",
			email="test_contact_two_customer@example.com",
			customer="_Test Customer 2",
		)
		# clear existing quotations
		self.clear_existing_quotations()

		# add first item
		update_cart("_Test Item", 1)

		quotation = self.test_get_cart_customer("_Test Customer 2")

		self.assertEqual(quotation.get("items")[0].item_code, "_Test Item")
		self.assertEqual(quotation.get("items")[0].qty, 1)
		self.assertEqual(quotation.get("items")[0].amount, 10)

		# add second item
		update_cart("_Test Item 2", 1)
		quotation = self.test_get_cart_customer("_Test Customer 2")
		self.assertEqual(quotation.get("items")[1].item_code, "_Test Item 2")
		self.assertEqual(quotation.get("items")[1].qty, 1)
		self.assertEqual(quotation.get("items")[1].amount, 20)

		self.assertEqual(len(quotation.get("items")), 2)

	def test_update_cart(self):
		# first, add to cart
		self.test_add_to_cart()

		# update first item
		update_cart("_Test Item", 5)
		quotation = self.test_get_cart_customer("_Test Customer 2")
		self.assertEqual(quotation.get("items")[0].item_code, "_Test Item")
		self.assertEqual(quotation.get("items")[0].qty, 5)
		self.assertEqual(quotation.get("items")[0].amount, 50)
		self.assertEqual(quotation.net_total, 70)
		self.assertEqual(len(quotation.get("items")), 2)

	def test_remove_from_cart(self):
		# first, add to cart
		self.test_add_to_cart()

		# remove first item
		update_cart("_Test Item", 0)
		quotation = self.test_get_cart_customer("_Test Customer 2")

		self.assertEqual(quotation.get("items")[0].item_code, "_Test Item 2")
		self.assertEqual(quotation.get("items")[0].qty, 1)
		self.assertEqual(quotation.get("items")[0].amount, 20)
		self.assertEqual(quotation.net_total, 20)
		self.assertEqual(len(quotation.get("items")), 1)

	@unittest.skip("Flaky in CI")
	def test_tax_rule(self):
		self.create_tax_rule()

		self.login_as_customer("test_contact_two_customer@example.com", "_Test Contact 2 For _Test Customer")
		create_address_and_contact(
			address_title="_Test Address for Customer 2",
			first_name="_Test Contact for Customer 2",
			email="test_contact_two_customer@example.com",
			customer="_Test Customer 2",
		)

		quotation = self.create_quotation()

		from erpnext.accounts.party import set_taxes

		tax_rule_master = set_taxes(
			quotation.party_name,
			"Customer",
			None,
			quotation.company,
			customer_group=None,
			supplier_group=None,
			tax_category=quotation.tax_category,
			billing_address=quotation.customer_address,
			shipping_address=quotation.shipping_address_name,
			use_for_shopping_cart=1,
		)

		self.assertEqual(quotation.taxes_and_charges, tax_rule_master)
		self.assertEqual(quotation.total_taxes_and_charges, 1000.0)

		self.remove_test_quotation(quotation)

	@change_settings(
		"Webshop Settings",
		{
			"company": "_Test Company",
			"enabled": 1,
			"default_customer_group": "_Test Customer Group",
			"price_list": "_Test Price List India",
			"show_price": 1,
			# //// Neoffice — upstream only checks stock when the order is PLACED
			# //// (_place_order), so it can add a stockless variant to the cart with
			# //// the default settings. We check at ADD time too, which is what the
			# //// setting's own label promises ("Allow items not in stock to be added
			# //// to cart"): a customer must not fill a basket the shop cannot ship.
			# //// This test is about publishing a template and ordering a variant that
			# //// has no Website Item of its own — nothing to do with stock — so it
			# //// opts out of the guard. The guard itself is pinned by the test below.
			"allow_items_not_in_stock": 1,
		},
	)
	def test_add_item_variant_without_web_item_to_cart(self):
		"Test adding Variants having no Website Items in cart via Template Web Item."
		from erpnext.controllers.item_variant import create_variant
		from erpnext.stock.doctype.item.test_item import make_item

		# //// Neoffice — reset the per-request settings cache before exercising the opt-out (3b14c6b8c "test(webshop): align the upstream suite with the behaviour this fork wants"): the @change_settings decorator above only writes the Webshop Settings doc, not this cache.
		# the settings doc is cached per request; the decorator above only wrote it
		frappe.local.shopping_cart_settings = None

		template_item = make_item(
			"Test-Tshirt-Temp",
			{
				"has_variants": 1,
				"variant_based_on": "Item Attribute",
				"attributes": [{"attribute": "Test Size"}, {"attribute": "Test Colour"}],
			},
		)
		variant = create_variant("Test-Tshirt-Temp", {"Test Size": "Small", "Test Colour": "Red"})
		variant.save()
		make_website_item(template_item)  # publish template not variant

		# //// Neoffice — the cart is filled by a customer account: update_cart refuses Administrator
		# //// (neoffice-maintenance#1763), and upstream ran this test as Administrator.
		self.login_as_customer()
		self.clear_existing_quotations()
		update_cart("Test-Tshirt-Temp-S-R", 1)

		cart = get_cart_quotation()  # test if cart page gets data without errors
		doc = cart.get("doc")

		self.assertEqual(doc.get("items")[0].item_name, "Test-Tshirt-Temp-S-R")

		# test if items are rendered without error
		frappe.render_template("templates/includes/cart/cart_items.html", cart)

	@change_settings(
		"Webshop Settings",
		{
			"company": "_Test Company",
			"enabled": 1,
			"default_customer_group": "_Test Customer Group",
			"price_list": "_Test Price List India",
			"allow_items_not_in_stock": 0,
		},
	)
	# //// Neoffice — added test, the counterpart of the opt-out in
	# //// test_add_item_variant_without_web_item_to_cart above. Upstream checks stock
	# //// only when the order is PLACED, so nothing upstream covers this guard.
	# //// Both directions are asserted: refused while the shop forbids it, accepted
	# //// as soon as the shop allows it — otherwise a cart that refused EVERYTHING
	# //// would pass the first half just as well.
	def test_out_of_stock_item_is_refused_by_the_cart(self):
		"""A stock item with nothing on the shelf cannot be put in the cart."""
		from erpnext.stock.doctype.item.test_item import make_item

		item = make_item("Test Out Of Stock Item", {"is_stock_item": 1})
		warehouse = frappe.db.get_value("Warehouse", {"company": "_Test Company", "is_group": 0}, "name")
		if not frappe.db.exists("Website Item", {"item_code": item.name}):
			web_item = make_website_item(item, save=False)
			web_item.website_warehouse = warehouse
			web_item.save()
		frappe.local.shopping_cart_settings = None
		self.login_as_customer()  # //// Neoffice — update_cart refuses Administrator (neoffice-maintenance#1763)
		self.clear_existing_quotations()

		with self.assertRaises(frappe.ValidationError) as refused:
			update_cart(item.name, 1)
		self.assertIn("not in stock", str(refused.exception))

		# ... and it goes through the moment the shop allows it
		frappe.db.set_single_value("Webshop Settings", "allow_items_not_in_stock", 1)
		frappe.local.shopping_cart_settings = None
		update_cart(item.name, 1)

		quotation = _get_cart_quotation()
		self.assertIn(item.name, [row.item_code for row in quotation.get("items")])

	@change_settings("Webshop Settings", {"save_quotations_as_draft": 1})
	def test_cart_without_checkout_and_draft_quotation(self):
		"Test impact of 'save_quotations_as_draft' checkbox."
		frappe.local.shopping_cart_settings = None
		# //// Neoffice — the cart is filled by a customer account: update_cart refuses Administrator
		# //// (neoffice-maintenance#1763), and upstream ran this test as Administrator.
		self.login_as_customer()
		self.clear_existing_quotations()

		# add item to cart
		update_cart("_Test Item", 1)
		quote_name = request_for_quotation()  # Request for Quote
		quote_doctstatus = cint(frappe.db.get_value("Quotation", quote_name, "docstatus"))

		self.assertEqual(quote_doctstatus, 0)

		frappe.db.set_single_value("Webshop Settings", "save_quotations_as_draft", 0)
		frappe.local.shopping_cart_settings = None
		update_cart("_Test Item", 1)
		quote_name = request_for_quotation()  # Request for Quote
		quote_doctstatus = cint(frappe.db.get_value("Quotation", quote_name, "docstatus"))

		self.assertEqual(quote_doctstatus, 1)

	# //// Neoffice — added test (44178504a1, 2025-11-25). Locks the fix of 0ef0381e9c: a
	# //// Customer created from the shop must come out with customer_primary_contact set
	# //// and the Contact flagged primary/billing — without it the portal showed the
	# //// buyer no contact and ERPNext could not invoice the order.
	def test_new_customer_has_primary_contact(self):
		"""Test that a new customer created from webshop has primary contact set correctly."""
		# Create a new user that doesn't have a customer yet
		test_email = "test_new_customer_primary@example.com"

		# Clean up any existing data
		if frappe.db.exists("User", test_email):
			# Delete associated contacts first
			contacts = frappe.get_all("Contact", filters={"email_id": test_email})
			for c in contacts:
				frappe.delete_doc("Contact", c.name, force=True)
			# Delete customer if exists
			customers = frappe.get_all("Customer", filters={"customer_name": ["like", "%test_new_customer%"]})
			for cust in customers:
				frappe.delete_doc("Customer", cust.name, force=True)
			frappe.delete_doc("User", test_email, force=True)

		# Create user
		user = frappe.get_doc({
			"doctype": "User",
			"user_type": "Website User",
			"email": test_email,
			"first_name": "Test",
			"last_name": "NewCustomer",
			"send_welcome_email": 0
		}).insert(ignore_permissions=True)
		user.add_roles("Customer")

		# Login as new user and get party (this should create customer + contact)
		frappe.set_user(test_email)
		party = get_party()

		# Verify customer was created
		self.assertTrue(frappe.db.exists("Customer", party.name))

		# Verify customer has primary contact set
		customer = frappe.get_doc("Customer", party.name)
		self.assertTrue(customer.customer_primary_contact, "Customer should have primary contact set")

		# Verify the contact has is_primary_contact flag
		contact = frappe.get_doc("Contact", customer.customer_primary_contact)
		self.assertEqual(contact.is_primary_contact, 1, "Contact should be marked as primary")
		self.assertEqual(contact.is_billing_contact, 1, "Contact should be marked as billing contact")

		# Cleanup
		frappe.set_user("Administrator")

	def create_tax_rule(self):
		tax_rule = frappe.get_test_records("Tax Rule")[0]
		try:
			frappe.get_doc(tax_rule).insert(ignore_if_duplicate=True)
		except frappe.DuplicateEntryError, ConflictingTaxRule:
			pass

	def create_quotation(self):
		quotation = frappe.new_doc("Quotation")

		values = {
			"doctype": "Quotation",
			"quotation_to": "Customer",
			"order_type": "Shopping Cart",
			"party_name": get_party(frappe.session.user).name,
			"docstatus": 0,
			"contact_email": get_email_address(),
			"selling_price_list": "_Test Price List Rest of the World",
			"currency": "USD",
			"taxes_and_charges": "_Test Tax 1 - _TC",
			"conversion_rate": 1,
			"transaction_date": nowdate(),
			"valid_till": add_months(nowdate(), 1),
			"items": [{"item_code": "_Test Item", "qty": 1}],
			"taxes": frappe.get_doc("Sales Taxes and Charges Template", "_Test Tax 1 - _TC").taxes,
			"company": "_Test Company",
		}

		quotation.update(values)

		quotation.insert(ignore_permissions=True)

		return quotation

	def remove_test_quotation(self, quotation):
		frappe.set_user("Administrator")
		quotation.delete()

	# helper functions
	def enable_shopping_cart(self):
		settings = frappe.get_doc("Webshop Settings")

		settings.update(
			{
				"enabled": 1,
				"company": "_Test Company",
				"default_customer_group": "_Test Customer Group",
				"quotation_series": "_T-Quotation-",
				"price_list": "_Test Price List India",
			}
		)

		# insert item price
		if not frappe.db.get_value(
			"Item Price", {"price_list": "_Test Price List India", "item_code": "_Test Item"}
		):
			frappe.get_doc(
				{
					"doctype": "Item Price",
					"price_list": "_Test Price List India",
					"item_code": "_Test Item",
					"price_list_rate": 10,
				}
			).insert()
			frappe.get_doc(
				{
					"doctype": "Item Price",
					"price_list": "_Test Price List India",
					"item_code": "_Test Item 2",
					"price_list_rate": 20,
				}
			).insert()

		settings.save()
		frappe.local.shopping_cart_settings = None

	def disable_shopping_cart(self):
		settings = frappe.get_doc("Webshop Settings")
		settings.enabled = 0
		settings.save()
		frappe.local.shopping_cart_settings = None

	def login_as_new_user(self):
		self.create_user_if_not_exists("test_cart_user@example.com")
		frappe.set_user("test_cart_user@example.com")

	def login_as_customer(
		self, email="test_contact_customer@example.com", name="_Test Contact For _Test Customer"
	):
		self.create_user_if_not_exists(email, name)
		frappe.set_user(email)

	def clear_existing_quotations(self):
		quotations = frappe.get_all(
			"Quotation",
			filters={"party_name": get_party().name, "order_type": "Shopping Cart", "docstatus": 0},
			order_by="modified desc",
			pluck="name",
		)

		for quotation in quotations:
			frappe.delete_doc("Quotation", quotation, ignore_permissions=True, force=True)

	def create_user_if_not_exists(self, email, first_name=None):
		if frappe.db.exists("User", {"email": email}):
			return

		user = frappe.get_doc(
			{
				"doctype": "User",
				"user_type": "Website User",
				"email": email,
				"send_welcome_email": 0,
				"first_name": first_name or email.split("@")[0],
			}
		).insert(ignore_permissions=True)

		user.add_roles("Customer")


def create_address_and_contact(**kwargs):
	if not frappe.db.get_value("Address", {"address_title": kwargs.get("address_title")}):
		frappe.get_doc(
			{
				"doctype": "Address",
				"address_title": kwargs.get("address_title"),
				"address_type": kwargs.get("address_type") or "Office",
				"address_line1": kwargs.get("address_line1") or "Station Road",
				"city": kwargs.get("city") or "_Test City",
				"state": kwargs.get("state") or "Test State",
				"country": kwargs.get("country") or "India",
				"links": [
					{"link_doctype": "Customer", "link_name": kwargs.get("customer") or "_Test Customer"}
				],
			}
		).insert()

	if not frappe.db.get_value("Contact", {"first_name": kwargs.get("first_name")}):
		contact = frappe.get_doc(
			{
				"doctype": "Contact",
				"first_name": kwargs.get("first_name"),
				"links": [
					{"link_doctype": "Customer", "link_name": kwargs.get("customer") or "_Test Customer"}
				],
			}
		)
		contact.add_email(kwargs.get("email") or "test_contact_customer@example.com", is_primary=True)
		contact.add_phone(kwargs.get("phone") or "+91 0000000000", is_primary_phone=True)
		contact.insert()


test_dependencies = [
	"Sales Taxes and Charges Template",
	"Price List",
	"Shipping Rule",
	"Currency Exchange",
	"Customer Group",
	"Lead",
	"Customer",
	"Contact",
	"Address",
	"Item",
	"Tax Rule",
]
