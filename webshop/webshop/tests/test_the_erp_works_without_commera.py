# //// Neoffice — added file (no upstream equivalent)
"""Part of the webshop's code lives in Commera. On a bench that lacks the app, whatever way brought it there, an item is
still saved and deleted, and an order, an invoice and a receipt are still submitted; the Error Log says what was skipped."""

import importlib
import sys
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from webshop.webshop import without_commera

ERP_EVENTS = {
	"Item": ("on_update", "after_delete"),
	"Sales Order": ("on_submit",),
	"Sales Invoice": ("on_submit",),
	"Purchase Receipt": ("on_submit",),
}


ADAPTED = ("webshop.webshop.multi_warehouse", "webshop.webshop.crud_events")


class AbsentCommera:
	"""What Python answers on a bench without the app, whichever of its modules is asked for."""

	def find_spec(self, name, path=None, target=None):
		if name == "commera":
			raise ModuleNotFoundError("No module named 'commera'", name="commera")


def get_hooked_paths() -> set[str]:
	"""The events of these documents whose code is Commera's."""
	from webshop import hooks

	paths = set()
	for doctype, events in ERP_EVENTS.items():
		for event in events:
			handlers = hooks.doc_events[doctype][event]
			paths.update([handlers] if isinstance(handlers, str) else handlers)
	return {path for path in paths if "website_item" in path or "multi_warehouse" in path}


class TestTheERPWorksWithoutCommera(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		# Only what imports Commera is loaded again: a class of Frappe loaded twice can no longer be put in the cache.
		reloaded = {
			name: sys.modules.pop(name)
			for name in list(sys.modules)
			if name.split(".")[0] == "commera" or name.startswith(ADAPTED)
		}
		absent = AbsentCommera()
		sys.meta_path.insert(0, absent)

		def bring_back():
			sys.meta_path.remove(absent)
			for name in [name for name in sys.modules if name.startswith(ADAPTED)]:
				del sys.modules[name]
			for name, module in reloaded.items():
				sys.modules[name] = module
				parent, _dot, child = name.rpartition(".")
				if parent in sys.modules:
					setattr(sys.modules[parent], child, module)

		self.addCleanup(bring_back)
		frappe.cache.delete_keys("webshop_without_commera")
		self.addCleanup(frappe.cache.delete_keys, "webshop_without_commera")

	def test_every_event_answers_and_the_log_says_what_was_skipped(self):
		paths = get_hooked_paths()
		self.assertEqual(len(paths), 5, paths)
		doc = frappe._dict(doctype="Item", name="ZZ", item_code="ZZ")
		for path in paths:
			with self.subTest(path=path), patch.object(frappe, "log_error") as logged:
				frappe.cache.delete_keys("webshop_without_commera")
				module, name = path.rsplit(".", 1)
				getattr(importlib.import_module(module), name)(doc, "event")
				logged.assert_called_once()

	def test_the_job_of_a_stock_voucher_does_not_fail(self):
		from webshop.webshop.seo import indexnow

		with (
			patch.object(indexnow, "active_key", return_value="key"),
			patch.object(frappe, "log_error") as logged,
		):
			indexnow.queue_availability_flips(["ZZ"])
		logged.assert_called_once()

	def test_an_item_is_saved_and_deleted(self):
		if "commera" in frappe.get_installed_apps():
			self.skipTest("Commera's own events on the Item would be looked for")
		item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": f"ZZ-ABSENT-{frappe.generate_hash(length=8)}",
				"item_name": "Lamp",
				"item_group": frappe.db.get_value("Item Group", {"is_group": 0}),
				"stock_uom": "Nos",
				"is_stock_item": 0,
			}
		).insert()
		item.item_name = "Desk lamp"
		item.save()
		self.assertEqual(frappe.db.get_value("Item", item.name, "item_name"), "Desk lamp")
		frappe.delete_doc("Item", item.name, force=True)
		self.assertFalse(frappe.db.exists("Item", item.name))

	def test_a_thousand_items_write_one_line_and_each_order_its_own(self):
		error = ModuleNotFoundError("No module named 'commera'", name="commera")
		with patch.object(frappe, "log_error") as logged:
			for _time in range(3):
				without_commera.skip(error, "a test", frappe._dict(doctype="Item", name="ZZ"))
			logged.assert_called_once()
			for name in ("SO-1", "SO-2"):
				without_commera.skip(error, "a test", frappe._dict(doctype="Sales Order", name=name))
		named = [call.kwargs["reference_name"] for call in logged.call_args_list]
		self.assertEqual(named, ["ZZ", "SO-1", "SO-2"], "an order that was skipped is always named")

	def test_another_broken_import_is_not_hidden(self):
		error = ModuleNotFoundError("No module named 'requests'", name="requests")
		self.assertRaises(ModuleNotFoundError, without_commera.skip, error, "a test", None)
		self.assertRaises(ModuleNotFoundError, without_commera.get_skipped_hook, error, "a test")
