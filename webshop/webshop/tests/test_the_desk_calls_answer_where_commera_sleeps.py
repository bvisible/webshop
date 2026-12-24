# //// Neoffice — added file (no upstream equivalent)
"""The desk calls the webshop by the path of a method. Some of that code lives in Commera now, and a site where Commera
sleeps refuses every web call to a method defined there (commera/dormant.py): such a path must be a method of the webshop."""

import importlib
import pathlib
import re
import unittest
from unittest.mock import patch

import frappe

import webshop

PACKAGE = pathlib.Path(webshop.__file__).parent
DESK_FILES = ("public/js/override/item.js",)
# The list of Website Items asks these while the webshop is installed; its script is Commera's.
ASKED_BY_THE_LIST = ("get_configured_sources", "bulk_set_item_source")
CALL = re.compile(r"""method:\s*["'](webshop\.[\w.]+)["']""")


class TestTheDeskCallsAnswerWhereCommeraSleeps(unittest.TestCase):
	def test_each_method_the_desk_names_is_the_webshops_own(self):
		for file in DESK_FILES:
			paths = sorted(set(CALL.findall((PACKAGE / file).read_text())))
			self.assertTrue(paths, file)
			for path in paths:
				with self.subTest(file=file, path=path):
					module, name = path.rsplit(".", 1)
					method = getattr(importlib.import_module(module), name)
					self.assertIn(method, frappe.whitelisted)
					self.assertEqual(method.__module__.split(".")[0], "webshop")

	def test_the_list_of_website_items_finds_its_two_methods_here(self):
		from webshop.webshop.doctype.website_item import website_item

		for name in ASKED_BY_THE_LIST:
			with self.subTest(name=name):
				method = getattr(website_item, name)
				self.assertIn(method, frappe.whitelisted)
				self.assertEqual(method.__module__.split(".")[0], "webshop")

	def test_the_item_goes_online_through_the_one_copy(self):
		from webshop.webshop.doctype.website_item import website_item

		with patch("commera.webshop_catalog.put_online.make_website_item", return_value="made") as made:
			for said, meant in (("1", 1), ("0", 0), (False, 0)):
				with patch.object(website_item.frappe, "has_permission"):
					self.assertEqual(website_item.make_website_item({"item_code": "ZZ"}, save=said), "made")
				made.assert_called_with({"item_code": "ZZ"}, save=meant)

	def test_the_right_comes_before_any_answer(self):
		"""Not saved, the draft says which warehouse holds the item; saved, « already exists » says it is in the shop."""
		from webshop.webshop.doctype.website_item import website_item

		for save in ("0", "1"):
			with (
				self.subTest(save=save),
				patch("commera.webshop_catalog.put_online.make_website_item") as made,
				patch.object(website_item.frappe, "has_permission", side_effect=frappe.PermissionError) as asked,
			):
				self.assertRaises(
					frappe.PermissionError, website_item.make_website_item, {"item_code": "ZZ"}, save=save
				)
				asked.assert_called_once_with("Website Item", "create", throw=True)
				made.assert_not_called()

	def test_the_button_is_drawn_for_who_may_publish(self):
		script = (PACKAGE / "public/js/override/item.js").read_text()
		asked = script.find('if (!frappe.model.can_create("Website Item")) return;')
		self.assertGreater(asked, 0)
		self.assertLess(asked, script.find('frm.add_custom_button(__("Publish in Website")'))
