# //// Neoffice — added file (no upstream equivalent)
import unittest
from unittest.mock import MagicMock, patch

import frappe
from commera.webshop_catalog import item_sync

from webshop.webshop.crud_events.item import update_website_item


class TestThePageFollowsItsItem(unittest.TestCase):
	"""An app that checked the right to change an item saves it with its own authority; its page is saved the same way."""

	def follow(self, ignore_permissions):
		"""The page of an item renamed with this authority, as it was when it was saved."""
		page = frappe._dict(flags=frappe._dict(), item_name="Cut")
		page.save = MagicMock(
			side_effect=lambda: saved.append((page.item_name, page.flags.ignore_permissions))
		)
		saved = []
		item = frappe._dict(item_code="ZZ-CUT", item_name="Cut and brushing")
		item.flags = frappe._dict(ignore_permissions=ignore_permissions)
		item.get_doc_before_save = lambda: frappe._dict(item_code="ZZ-CUT", item_name="Cut")
		with (
			patch.object(item_sync.frappe, "db", MagicMock(**{"exists.return_value": "WEB-1"})),
			patch.object(item_sync.frappe, "get_meta"),
			patch.object(item_sync.frappe, "get_doc", return_value=page),
		):
			update_website_item.execute(item)
		return saved

	def test_the_page_of_an_item_saved_by_an_app_is_saved_too(self):
		self.assertEqual(self.follow(True), [("Cut and brushing", True)])

	def test_the_page_of_an_item_a_person_saves_still_asks_for_her_right(self):
		self.assertEqual(self.follow(None), [("Cut and brushing", None)])
