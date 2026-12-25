# //// Neoffice — added file (no upstream equivalent).
"""Two customers who are one, merged at the desk, each with a brand for their catalogues and an access to the partner API
(catalogue/merged_customers.py).

A customer has one of each: the merge ended in « Duplicate entry », in a job, while the desk said « renamed ». A key in use is
never cut nor widened unsaid, and the merge is played by who makes it: a sales manager.
"""

from unittest import mock

import frappe
from frappe.tests.roles import as_role
from frappe.tests.utils import FrappeTestCase

from webshop.webshop.catalogue.api import DOCTYPE as PROFILE
from webshop.webshop.partner_api import access
from webshop.webshop.tests.utils import PREFIX

ACCESS = access.DOCTYPE


class TestTwoCustomersMerged(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		# A merge commits nothing itself, and nothing of a test may stay
		no_commit = mock.patch.object(frappe.local.db, "commit")
		no_commit.start()
		self.addCleanup(frappe.db.rollback)
		self.addCleanup(no_commit.stop)
		self.addCleanup(frappe.set_user, "Administrator")
		tag = frappe.generate_hash(length=6)
		self.going, self.kept = f"{PREFIX} Merge Going {tag}", f"{PREFIX} Merge Kept {tag}"
		for name in (self.going, self.kept):
			self.make_customer(name)

	def make_customer(self, name):
		customer = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": name,
				"customer_type": "Company",
				"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}, "name"),
				"territory": frappe.db.get_value("Territory", {"is_group": 0}, "name"),
			}
		).insert(ignore_permissions=True)
		if customer.name != name:  # a site that numbers its customers
			frappe.rename_doc("Customer", customer.name, name, force=True, show_alert=False)

	def make_access(self, customer, status=access.ACTIVE, key=True):
		doc = frappe.get_doc(
			{"doctype": ACCESS, "customer": customer, "status": access.ACTIVE, "calls_per_minute": 60}
		).insert(ignore_permissions=True)
		sent = access.new_key(customer)[0] if key else None
		doc.db_set("status", status)
		return sent

	def make_brand(self, customer, name, markup):
		doc = {"doctype": PROFILE, "customer": customer, "brand_name": name, "default_markup_percent": markup}
		return frappe.get_doc(doc).insert(ignore_permissions=True)

	def merge(self):
		"""Returns what the desk is told. Heard as it is said: what another app does further in the merge may empty the messages."""
		with as_role("sales_manager"), mock.patch.object(frappe, "msgprint", wraps=frappe.msgprint) as told:
			frappe.rename_doc("Customer", self.going, self.kept, merge=True)
		return str(told.call_args_list)

	def records(self, doctype, *fields):
		either = ["in", [self.going, self.kept]]
		return frappe.get_all(
			doctype, {"customer": either}, ["name", "customer", *fields], as_list=True, order_by="name"
		)

	# --- the access to the partner API -----------------------------------------------------------------

	def what_the_access_opens(self):
		# Frappe dates the record that stays
		return {
			field: value
			for field, value in access.get(self.kept).as_dict().items()
			if field not in ("modified", "modified_by")
		}

	def test_a_key_in_use_refuses_the_merge_and_nothing_moves(self):
		self.make_access(self.going)
		self.make_access(self.kept)
		before = self.records(ACCESS, "status", "key_id")

		with self.assertRaises(frappe.ValidationError) as refused:
			self.merge()

		self.assertIn(self.going, str(refused.exception))
		self.assertEqual(self.records(ACCESS, "status", "key_id"), before)

	def test_the_access_of_who_stays_is_left_as_it_is(self):
		self.make_access(self.going, access.SUSPENDED)
		self.make_access(self.kept)
		kept = self.what_the_access_opens()

		told = self.merge()

		self.assertEqual(self.records(ACCESS), ((self.kept, self.kept),))
		self.assertEqual(self.what_the_access_opens(), kept)
		self.assertFalse(frappe.db.exists(ACCESS, self.going))
		self.assertIn("stays as it is", told)

	def test_the_only_access_of_the_two_refuses_too_while_its_key_is_in_use(self):
		self.make_access(self.going)

		with self.assertRaises(frappe.ValidationError):
			self.merge()

		self.assertEqual(self.records(ACCESS), ((self.going, self.going),))

	def test_the_only_access_of_the_two_follows_and_staff_still_hold_it(self):
		sent = self.make_access(self.going, access.SUSPENDED)
		buyer = f"{PREFIX}-{frappe.generate_hash(length=8)}@example.com".lower()
		frappe.get_doc(
			{
				"doctype": "User",
				"email": buyer,
				"first_name": "Buyer",
				"user_type": "Website User",
				"send_welcome_email": 0,
			}
		).insert(ignore_permissions=True)
		frappe.db.set_value(ACCESS, {"customer": self.going}, "requested_by", buyer)

		self.merge()
		# The account of the buyer of the customer who goes may be deleted with them (neoffice_theme)
		frappe.delete_doc("User", buyer, force=True, ignore_permissions=True)

		self.assertEqual(self.records(ACCESS, "status"), ((self.kept, self.kept, access.SUSPENDED),))
		self.assertEqual(f"{access.KEY_PREFIX}{access.get(self.kept).key_id}", sent.split(".")[0])
		access.resume(self.kept)
		access.revoke_key(self.kept)
		self.assertEqual(
			self.records(ACCESS, "status", "key_id"), ((self.kept, self.kept, access.ACTIVE, None),)
		)

	# --- the brand of the catalogues -------------------------------------------------------------------

	def test_the_brand_and_the_margins_of_who_stays_are_kept(self):
		self.make_brand(self.going, "Going brand", 10)
		self.make_brand(self.kept, "Kept brand", 40)

		told = self.merge()

		self.assertEqual(
			self.records(PROFILE, "brand_name", "default_markup_percent"),
			((self.kept, self.kept, "Kept brand", 40.0),),
		)
		self.assertFalse(frappe.db.exists(PROFILE, self.going))
		self.assertIn("Kept", told)

	def test_the_logo_of_the_other_brand_is_kept_and_is_not_the_one_shown(self):
		logos = {}
		for customer in (self.kept, self.going):
			profile = self.make_brand(customer, "Brand", 10)
			logos[customer] = frappe.get_doc(
				{
					"doctype": "File",
					"file_name": f"logo-{frappe.generate_hash(length=10)}.txt",
					"content": customer,
					"is_private": 1,
					"attached_to_doctype": PROFILE,
					"attached_to_name": profile.name,
					"attached_to_field": "logo",
				}
			).insert(ignore_permissions=True)
			self.addCleanup(logos[customer].delete_file_data_content)

		self.merge()

		attached = {"attached_to_doctype": PROFILE, "attached_to_name": self.kept}
		self.assertEqual(frappe.db.count("File", attached), 2)
		self.assertTrue(logos[self.going].exists_on_disk())
		self.assertEqual(
			frappe.get_all("File", {**attached, "attached_to_field": "logo"}, pluck="name"),
			[logos[self.kept].name],
		)

	def test_the_only_brand_of_the_two_follows_with_its_margins(self):
		brand = self.make_brand(self.going, "Going brand", 10)
		brand.append("markup_rules", {"rule_type": "Brand", "target": "Any", "markup_percent": 25})
		brand.flags.ignore_validate = True
		brand.save(ignore_permissions=True)

		self.merge()

		self.assertEqual(self.records(PROFILE, "brand_name"), ((self.kept, self.kept, "Going brand"),))
		self.assertEqual(
			[row.markup_percent for row in frappe.get_doc(PROFILE, self.kept).markup_rules], [25]
		)

	def test_a_customer_renamed_keeps_their_brand(self):
		self.make_brand(self.going, "Going brand", 10)

		with as_role("sales_manager"):
			frappe.rename_doc("Customer", self.going, f"{self.going} Renamed")

		self.assertEqual(frappe.db.get_value(PROFILE, f"{self.going} Renamed", "brand_name"), "Going brand")
