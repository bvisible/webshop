# //// Neoffice — added file (no upstream equivalent)
# A rule the ERP cannot compute (a unit with no conversion factor) is not offered, and the ERP's message stays
# with the merchant. Nothing of the site is read or written.

import unittest
from unittest.mock import patch

import frappe

from webshop.webshop.shopping_cart.cart import can_price_shipping_rule


class TestUnpriceableShippingRule(unittest.TestCase):
	def price_with(self, rule: frappe._dict) -> bool:
		with patch.object(frappe, "get_cached_doc", return_value=rule), patch.object(frappe, "log_error"):
			return can_price_shipping_rule("_Test Rule", frappe._dict(items=[]))

	def test_a_refused_rule_is_not_priced_and_the_buyer_is_not_told_why(self):
		def refuse(quotation):
			frappe.throw("No conversion factor between Kg and Gram")

		shown = list(frappe.local.message_log)
		rule = frappe._dict(
			calculate_based_on="Multiple Constraints", get_shipping_amount_from_multiple_constraints=refuse
		)

		self.assertFalse(self.price_with(rule))
		self.assertEqual(frappe.local.message_log, shown)

	def test_a_rule_the_erp_computes_is_priced_even_at_zero(self):
		rule = frappe._dict(
			calculate_based_on="Multiple Constraints",
			get_shipping_amount_from_multiple_constraints=lambda quotation: 0.0,
		)

		self.assertTrue(self.price_with(rule))

	def test_another_kind_of_rule_is_left_alone(self):
		self.assertTrue(self.price_with(frappe._dict(calculate_based_on="Fixed")))
