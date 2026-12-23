# //// Neoffice — added file (no upstream equivalent)
import unittest
from unittest.mock import patch

import frappe

from webshop.webshop.crud_events.item import validate_duplicate_website_item as guard

ROWS = [frappe._dict(item_code="ZZ-LEAVES", name="WEB-1"), frappe._dict(item_code="ZZ-STAYS", name="WEB-2")]
merged = []


def take(leaving, kept):
	merged.append((leaving, kept))


class TestTwoItemsEachWithAWebsiteItem(unittest.TestCase):
	def merge(self, takers):
		merged.clear()
		with (
			patch.object(guard.frappe, "get_all", return_value=ROWS),
			patch.object(guard.frappe, "get_hooks", return_value=takers),
		):
			guard.execute(None, old_name="ZZ-LEAVES", new_name="ZZ-STAYS", merge=True)

	def test_the_app_that_keeps_the_shop_merges_them(self):
		self.merge([f"{__name__}.take"])

		self.assertEqual(merged, [("WEB-1", "WEB-2")])

	def test_without_one_the_merge_is_refused_as_before(self):
		with self.assertRaises(guard.DataValidationError):
			self.merge([])
