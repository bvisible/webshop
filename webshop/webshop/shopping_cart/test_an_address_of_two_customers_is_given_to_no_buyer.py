# //// Neoffice — added file (no upstream equivalent): the first visit of a buyer made them the owner of every address of
# //// their customer, those the office had made for another customer too.
"""A buyer who comes to the shop is given the addresses that are their customer's, and not those of somebody else.

Frappe lets the account that owns an address change it, and delete it where the instance gives that right. The shop gives
a buyer the addresses of their customer on their first visit: one the office had made for two customers went to the first
buyer who came, and the deliveries of the other customer went where they said. Beside it, what must stay: they read it and
choose it at the checkout, and the addresses that are theirs alone are still given.
"""

from unittest import mock

import frappe
import frappe.client
from erpnext.accounts.party import get_party_shipping_address
from frappe.tests.roles import as_role, make_persona
from frappe.tests.utils import FrappeTestCase
from webshop.webshop.shopping_cart.shop_rights import save_as_shop

from webshop.webshop.shopping_cart import cart

BUYER = "zz-buyer-of-a-shared-address@example.com"


class TestAnAddressOfTwoCustomersIsGivenToNoBuyer(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		# The shop commits what it gives: nothing of it stays on a site several people share
		held = mock.patch.object(frappe.db, "commit")
		held.start()
		self.addCleanup(held.stop)
		self.open_the_shop()
		self.mine, self.theirs = self.a_customer("Mine"), self.a_customer("Theirs")
		self.shared = self.the_office_files(("Customer", self.mine), ("Customer", self.theirs))
		self.own = self.the_office_files(("Customer", self.mine), is_shipping_address=0)
		self.nobody_knows_the_buyer()
		make_persona("portal_customer", email=BUYER, customer=self.mine)

	# ----------------------------------------------------------------- the scenery

	def open_the_shop(self):
		"""A closed one sends the buyer to /contact."""
		group = frappe.db.get_value("Customer Group", {"is_group": 0}, "name")
		company = frappe.db.get_single_value("Webshop Settings", "company") or frappe.db.get_value(
			"Company", {}, "name"
		)
		prices = {
			"doctype": "Price List",
			"price_list_name": f"ZZ Shared {frappe.generate_hash(length=6)}",
			"currency": frappe.db.get_value("Company", company, "default_currency"),
			"selling": 1,
			"enabled": 1,
		}
		opened = {
			"enabled": 1,
			"enable_checkout": 0,
			"guest_customer": None,
			"default_customer_group": group,
			"company": company,
			"price_list": frappe.get_doc(prices).insert(ignore_permissions=True).name,
		}
		as_it_was = {field: frappe.db.get_single_value("Webshop Settings", field) for field in opened}
		self.keep_in_the_settings(opened)
		self.addCleanup(self.keep_in_the_settings, as_it_was)

	def keep_in_the_settings(self, values: dict):
		for field, value in values.items():
			frappe.db.set_single_value("Webshop Settings", field, value)
		frappe.clear_document_cache("Webshop Settings", "Webshop Settings")

	def nobody_knows_the_buyer(self):
		"""Each test is their first visit: the one before tied their contact to its customers."""
		for contact in frappe.get_all(
			"Contact Email", {"email_id": BUYER, "parenttype": "Contact"}, pluck="parent"
		):
			frappe.delete_doc("Contact", contact, force=True, ignore_permissions=True)
		frappe.db.delete("Portal User", {"user": BUYER})

	def a_customer(self, which):
		group = frappe.db.get_value("Customer Group", {"is_group": 0}, "name")
		customer = {
			"doctype": "Customer",
			"customer_name": f"ZZ Shared {which} {frappe.generate_hash(length=6)}",
			"customer_type": "Company",
			"customer_group": group,
			"territory": frappe.db.get_value("Territory", {"is_group": 0}, "name"),
		}
		return frappe.get_doc(customer).insert(ignore_permissions=True).name

	def what_they_were(self):
		"""A lead, the opportunity it gave and a prospect, by the field of the customer that keeps each."""
		mark = frappe.generate_hash(length=6)
		company = frappe.db.get_value("Company", {}, "name")

		def made(**values):
			return frappe.get_doc(values).insert(ignore_permissions=True, ignore_mandatory=True).name

		lead = made(doctype="Lead", lead_name=f"ZZ {mark}")
		opportunity = made(
			doctype="Opportunity", opportunity_from="Lead", party_name=lead, company=company, currency="CHF"
		)
		prospect = made(doctype="Prospect", company_name=f"ZZ {mark}", company=company)
		return {
			"lead_name": ("Lead", lead),
			"opportunity_name": ("Opportunity", opportunity),
			"prospect_name": ("Prospect", prospect),
		}

	def an_address(self, *parties, **values):
		return {
			"doctype": "Address",
			"address_title": f"ZZ {frappe.generate_hash(length=6)}",
			"address_type": "Shipping",
			"address_line1": "Rue du Depot",
			"city": "Lausanne",
			"country": "Switzerland",
			"is_shipping_address": 1,
			"links": [{"link_doctype": party, "link_name": name} for party, name in parties],
			**values,
		}

	def the_office_files(self, *parties, **values):
		with as_role("sales_user"):
			return frappe.get_doc(self.an_address(*parties, **values)).insert().name

	def the_buyer_comes(self):
		with as_role(BUYER):
			self.assertEqual(cart.get_party().name, self.mine)

	def they_put_something_in_their_cart(self):
		"""An empty cart is not kept."""
		item = {
			"doctype": "Item",
			"item_code": f"ZZ Shared {frappe.generate_hash(length=6)}",
			"item_group": frappe.db.get_value("Item Group", {"is_group": 0}, "name"),
			"stock_uom": frappe.db.get_value("UOM", {"enabled": 1}, "name"),
			"is_stock_item": 0,
		}
		item = frappe.get_doc(item).insert(ignore_permissions=True)
		sold = {"doctype": "Website Item", "item_code": item.name, "web_item_name": item.name}
		frappe.get_doc(sold).insert(ignore_permissions=True)
		with as_role(BUYER):
			quotation = cart._get_cart_quotation()
			quotation.append("items", {"item_code": item.name, "qty": 1, "rate": 10})
			quotation.flags.ignore_mandatory = True
			return save_as_shop(quotation, ignore_permissions=True).name

	def owner_of(self, address):
		return frappe.db.get_value("Address", address, "owner")

	def moves(self, address):
		"""The buyer writes another street on it, by the method any account may call."""
		with as_role(BUYER):
			frappe.client.set_value("Address", address, "address_line1", "Rue d'Ailleurs")

	# ------------------------------------------------------------------ what is refused

	def test_the_deliveries_of_the_other_customer_stay_where_the_office_said(self):
		self.the_buyer_comes()
		self.assertNotEqual(self.owner_of(self.shared), BUYER)
		with self.assertRaises(frappe.PermissionError):
			self.moves(self.shared)
		self.assertEqual(get_party_shipping_address("Customer", self.theirs), self.shared)
		self.assertEqual(frappe.db.get_value("Address", self.shared, "address_line1"), "Rue du Depot")

	def test_nor_is_an_address_of_ours_or_of_a_supplier_given(self):
		"""Ours is printed on every invoice, and a supplier's is where we send what goes back."""
		supplier = {"doctype": "Supplier", "supplier_name": f"ZZ Shared {frappe.generate_hash(length=6)}"}
		supplier = frappe.get_doc(supplier).insert(ignore_permissions=True, ignore_mandatory=True).name
		others = {
			"Supplier": supplier,
			"Company": frappe.db.get_value("Company", {}, "name"),
			"Warehouse": frappe.db.get_value("Warehouse", {"is_group": 0}, "name"),
		}
		made = {}
		for party, name in others.items():
			self.assertTrue(name, party)
			# No tick: it would take the one of a real company's address
			address = self.an_address(("Customer", self.mine), (party, name), is_shipping_address=0)
			made[party] = frappe.get_doc(address).insert().name  # a seller files none for the company
		self.the_buyer_comes()
		for party, address in made.items():
			with self.subTest(party=party):
				self.assertNotEqual(self.owner_of(address), BUYER)

	def test_nor_the_addresses_of_the_customer_a_supplier_is_named_after(self):
		"""The contact of a supplier has its party here too, and a customer may bear the same name."""
		supplier = {"doctype": "Supplier", "supplier_name": self.theirs}
		frappe.get_doc(supplier).insert(ignore_permissions=True, ignore_mandatory=True, set_name=self.theirs)
		alone = self.the_office_files(("Customer", self.theirs), is_shipping_address=0)
		contact = frappe.db.get_value("Contact Email", {"email_id": BUYER, "parenttype": "Contact"}, "parent")
		contact = frappe.get_doc("Contact", contact)
		contact.set("links", [{"link_doctype": "Supplier", "link_name": self.theirs}])
		contact.save(ignore_permissions=True)
		with as_role(BUYER):
			party = cart.get_party()
		self.assertEqual((party.doctype, party.name), ("Supplier", self.theirs))
		self.assertNotEqual(self.owner_of(alone), BUYER)

	# ----------------------------------------------------------------------- what stays

	def test_they_read_it_and_choose_it_at_the_checkout(self):
		self.the_buyer_comes()
		quotation = self.they_put_something_in_their_cart()
		with as_role(BUYER):
			for offered in (
				cart.get_customer_addresses,
				cart.get_shipping_addresses,
				cart.get_billing_addresses,
			):
				with self.subTest(offered=offered.__name__):
					shown = {row["name"]: row["display"] for row in offered()}
					self.assertEqual(set(shown), {self.shared, self.own})
					self.assertIn("Rue du Depot", shown[self.shared])
			for kind, field in (("Shipping", "shipping_address_name"), ("Billing", "customer_address")):
				with self.subTest(kind=kind):
					cart.update_cart_address(kind, self.shared)
					self.assertEqual(frappe.db.get_value("Quotation", quotation, field), self.shared)

	def test_the_address_of_their_customer_alone_is_given_and_changed(self):
		self.the_buyer_comes()
		self.assertEqual(self.owner_of(self.own), BUYER)
		self.moves(self.own)
		self.assertEqual(frappe.db.get_value("Address", self.own, "address_line1"), "Rue d'Ailleurs")

	def test_so_is_the_one_of_two_customers_that_are_both_theirs(self):
		make_persona("portal_customer", email=BUYER, customer=self.theirs)
		with as_role(BUYER):
			self.assertIn(cart.get_party().name, (self.mine, self.theirs))
		self.assertEqual(self.owner_of(self.shared), BUYER)

	def test_so_is_the_one_of_the_lead_they_were_and_of_no_other(self):
		"""ERPNext leaves on the address of a customer the lead it was, and a lead of somebody else may become one."""
		were, others = self.what_they_were(), self.what_they_were()
		frappe.db.set_value("Customer", self.mine, {field: name for field, (_, name) in were.items()})
		mine, not_ticked = ("Customer", self.mine), {"is_shipping_address": 0}
		known = frappe.get_doc(self.an_address(mine, *were.values(), **not_ticked)).insert().name
		shared = {
			other[0]: frappe.get_doc(self.an_address(mine, other, **not_ticked)).insert().name
			for other in others.values()
		}
		self.the_buyer_comes()
		self.assertEqual(self.owner_of(known), BUYER)
		for party, address in shared.items():
			with self.subTest(party=party):
				self.assertNotEqual(self.owner_of(address), BUYER)
