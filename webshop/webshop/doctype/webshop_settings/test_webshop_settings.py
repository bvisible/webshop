# Copyright (c) 2022, Frappe Technologies Pvt. Ltd. and Contributors
# See license.txt
import unittest

import frappe

from webshop.webshop.doctype.webshop_settings.webshop_settings import (
	ShoppingCartSetupError,
)


class TestWebshopSettings(unittest.TestCase):
	def tearDown(self):
		frappe.db.rollback()

	def test_tax_rule_validation(self):
		# //// Neoffice — every shipping rule is put back exactly as it was. The previous version
		# //// re-enabled them all indiscriminately, so a shop that had a rule disabled on
		# //// purpose came out of the test suite with it enabled (0971ecdb0a, 2026-08-29 "réparer la suite Python et trois défauts qu'elle cachait").
		# Put every rule back the way it was, one by one. The previous version
		# committed `set use_for_shopping_cart = 0` across the table and then set
		# them ALL to 1 — on a live site that silently enrols every tax rule in
		# the shopping cart, including the ones deliberately kept out of it.
		# //// Neoffice — renamed to English identifiers (83f9f23aa "chore(webshop): English identifiers in test_webshop_settings"): this helper and its locals were in French (avant, _restaurer_regles, nom, valeur).
		before = {
			r.name: r.use_for_shopping_cart
			for r in frappe.get_all("Tax Rule", fields=["name", "use_for_shopping_cart"])
		}
		# //// Neoffice — renamed to English identifiers, see above (83f9f23aa).
		self.addCleanup(self._restore_tax_rules, before)

		frappe.db.set_value("Tax Rule", {}, "use_for_shopping_cart", 0, update_modified=False)
		frappe.db.commit()  # nosemgrep

		cart_settings = frappe.get_doc("Webshop Settings")
		cart_settings.enabled = 1
		if not frappe.db.get_value("Tax Rule", {"use_for_shopping_cart": 1}, "name"):
			self.assertRaises(ShoppingCartSetupError, cart_settings.validate_tax_rule)

	# //// Neoffice — see above.
	def _restore_tax_rules(self, before):
		for name, value in before.items():
			frappe.db.set_value("Tax Rule", name, "use_for_shopping_cart", value, update_modified=False)
		frappe.db.commit()

	def test_invalid_filter_fields(self):
		"Check if Item fields are blocked in Webshop Settings filter fields."
		from frappe.custom.doctype.custom_field.custom_field import create_custom_field

		setup_webshop_settings({"enable_field_filters": 1})

		create_custom_field(
			"Item",
			dict(owner="Administrator", fieldname="test_data", label="Test", fieldtype="Data"),
		)
		settings = frappe.get_doc("Webshop Settings")
		settings.append("filter_fields", {"fieldname": "test_data"})

		self.assertRaises(frappe.ValidationError, settings.save)

	# //// Neoffice — the gift-card switch decides whether the card is on sale, the flag
	# //// says which item is the card: unchecking must not clear it, or the catalogue filter
	# //// has nothing left to filter (neoffice-maintenance#318, 2026-09-09).
	def test_disabling_gift_cards_keeps_the_template_flagged(self):
		from unittest.mock import MagicMock, patch

		from webshop.webshop.doctype.webshop_settings.webshop_settings import WebshopSettings

		settings = WebshopSettings(
			{"doctype": "Webshop Settings", "name": "Webshop Settings", "enable_gift_cards": 0, "gift_card_template": "WEB-ITM-GIFT"}
		)
		old = MagicMock(enable_gift_cards=1, gift_card_template="WEB-ITM-GIFT")
		with patch("frappe.get_doc", return_value=old), patch("frappe.db.set_value") as set_value:
			settings.update_gift_card_template()
		calls = [c.args for c in set_value.call_args_list]
		self.assertNotIn(("Website Item", "WEB-ITM-GIFT", "is_gift_card", 0), calls)
		self.assertIn(("Website Item", "WEB-ITM-GIFT", "is_gift_card", 1), calls)

	# //// Neoffice — the currency-symbol cache is dropped on save. The method doing it was named
	# //// after_save, a hook Frappe never calls, from 2025-07-03 until frappe's semgrep rules
	# //// flagged it (2026-09-24): a shop that changed the setting kept the old display for an hour.
	def test_saving_drops_the_currency_symbol_cache(self):
		from webshop.webshop.doctype.webshop_settings.webshop_settings import WebshopSettings

		frappe.cache().set_value("webshop_hide_currency_symbol", "Yes")
		settings = WebshopSettings({"doctype": "Webshop Settings", "name": "Webshop Settings"})
		settings.on_update()  # the hook Document.save() runs once the row is written
		self.assertIsNone(frappe.cache().get_value("webshop_hide_currency_symbol"))

	def test_changing_the_gift_card_template_moves_the_flag(self):
		from unittest.mock import MagicMock, patch

		from webshop.webshop.doctype.webshop_settings.webshop_settings import WebshopSettings

		settings = WebshopSettings(
			{"doctype": "Webshop Settings", "name": "Webshop Settings", "enable_gift_cards": 1, "gift_card_template": "WEB-ITM-NEW"}
		)
		old = MagicMock(enable_gift_cards=1, gift_card_template="WEB-ITM-OLD")
		with patch("frappe.get_doc", return_value=old), patch("frappe.db.set_value") as set_value:
			settings.update_gift_card_template()
		self.assertEqual(
			[c.args for c in set_value.call_args_list],
			[("Website Item", "WEB-ITM-OLD", "is_gift_card", 0), ("Website Item", "WEB-ITM-NEW", "is_gift_card", 1)],
		)


	# //// Neoffice — an app that draws the category tree (Commera) hears of a new order.
	def test_a_new_category_order_is_told_to_the_apps_that_draw_the_tree(self):
		"""The weights are written without any event: the hook is the only way a shop hears of them."""
		from unittest.mock import patch

		from webshop.webshop.doctype.webshop_settings.webshop_settings import save_category_order

		told = []
		real_hooks, real_attr = frappe.get_hooks, frappe.get_attr

		def hooks(hook=None, *args, **kwargs):
			return ["listener"] if hook == "shop_categories_changed" else real_hooks(hook, *args, **kwargs)

		def attr(path, *args, **kwargs):
			return (lambda: told.append(path)) if path == "listener" else real_attr(path, *args, **kwargs)

		group = frappe.get_all("Item Group", fields=["name", "weightage"], limit=1)[0]
		self.addCleanup(frappe.db.commit)
		self.addCleanup(frappe.db.set_value, "Item Group", group.name, "weightage", group.weightage)

		with patch.object(frappe, "get_hooks", hooks), patch.object(frappe, "get_attr", attr):
			save_category_order([{"name": group.name, "weightage": (group.weightage or 0) + 10}])

		self.assertEqual(told, ["listener"])

	# //// Neoffice — a dict as a name is a filter: the categories it matches would all be rewritten.
	def test_a_category_name_that_is_a_filter_changes_nothing(self):
		from unittest.mock import patch

		from webshop.webshop.doctype.webshop_settings.webshop_settings import save_category_order

		with patch("frappe.db.set_value") as set_value, patch("frappe.db.commit"):
			result = save_category_order([{"name": {"name": ["like", "%"]}, "weightage": 999}])

		set_value.assert_not_called()
		self.assertEqual(result["updated"], [])


def setup_webshop_settings(values_dict):
	"Accepts a dict of values that updates Webshop Settings."
	if not values_dict:
		return

	doc = frappe.get_doc("Webshop Settings", "Webshop Settings")
	doc.update(values_dict)
	doc.save()


test_dependencies = ["Tax Rule"]
