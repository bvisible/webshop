# //// Neoffice — added file (no upstream equivalent)
"""Commera holds the types of the shop. Where it is missing Frappe would delete them at the end of a migrate, and leave
their rows to nobody: setup/commera_first.py refuses before anything is changed."""

import os
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from webshop import hooks
from webshop.setup import commera_first

OTHERS = ["frappe", "erpnext", "payments", "webshop"]


def read_modules() -> dict[str, str]:
	filters = {"name": ("in", commera_first.TYPES)}
	return dict(frappe.get_all("DocType", filters=filters, fields=["name", "module"], as_list=True))


class TestAMigrateDoesNotStartWithoutCommera(FrappeTestCase):
	def test_it_is_asked_before_anything_else(self):
		self.assertEqual(hooks.before_migrate, "webshop.setup.commera_first.check")
		self.assertIn("bvisible/commera", hooks.required_apps)

	def test_a_site_without_the_app_is_refused_and_keeps_its_types(self):
		before = read_modules()
		self.assertEqual(sorted(before), sorted(commera_first.TYPES))
		with (
			patch.object(frappe, "get_installed_apps", return_value=OTHERS),
			patch.object(frappe, "clear_cache") as cleared,
			self.assertRaisesRegex(commera_first.CommeraIsMissing, "Website Item.*install-app commera"),
		):
			commera_first.check()
		cleared.assert_not_called()
		self.assertEqual(read_modules(), before)

	def test_an_earlier_commera_which_does_not_hold_them_is_refused_too(self):
		gone = os.path.join("webshop_settings", "webshop_settings.json")
		real = os.path.exists
		with (
			patch.object(
				commera_first.os.path, "exists", side_effect=lambda path: not str(path).endswith(gone) and real(path)
			),
			self.assertRaisesRegex(commera_first.CommeraIsMissing, "definitions of Webshop Settings are"),
		):
			commera_first.check()

	def test_a_type_still_filed_under_the_webshop_goes_to_commera_before_the_patches(self):
		"""A patch that reads a Website Item loads its child tables, whose classes left the webshop."""
		frappe.db.set_value("DocType", "Website Item Video", "module", "Webshop", update_modified=False)
		commera_first.check()
		self.assertEqual(set(read_modules().values()), {commera_first.MODULE})
		self.assertTrue(frappe.new_doc("Website Item").append("videos", {}))

	def test_the_webshop_brings_none_of_them_any_more(self):
		folder = frappe.get_app_path("webshop", "webshop", "doctype")
		brought = [
			name
			for name in commera_first.TYPES
			if os.path.exists(os.path.join(folder, frappe.scrub(name), f"{frappe.scrub(name)}.json"))
		]
		self.assertEqual(brought, [])

	def test_the_two_rich_classes_extend_commeras(self):
		for doctype in ("Website Item", "Webshop Settings"):
			with self.subTest(doctype=doctype):
				served = type(frappe.new_doc(doctype))
				self.assertTrue(any(base.__module__.startswith("webshop.") for base in served.__mro__))
				self.assertTrue(any(base.__module__.startswith("commera.") for base in served.__mro__))
