# //// Neoffice — added file (no upstream equivalent).
"""The Stripe tile of the checkout takes no card: it asks for the cart's payment, then leads to our payment page (28.12.2026).

The card was typed inside the tile and charged from the browser's token: no Payment Intent knew of the charge,
and a tab closed in between lost the order of a paid cart. What the page does is played in the payments app and on screen
(`tests/e2e/specs/05-stripe-payment.spec.js`); held here, what the tile asks and for which account.
"""

import json
import re
from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.tests.roles import as_role
from frappe.tests.utils import FrappeTestCase

from webshop.templates.pages.checkout import get_payment_methods

TILE = "templates/payments/stripe.html"


class TestTheStripeTileLeadsToOurPaymentPage(FrappeTestCase):
	def tile(self, **context):
		asked = {
			"gateway_name": "Stripe-Second account",
			"doc": frappe._dict(name="SAL-QTN-1"),
			"amount": 39.9,
			"currency": "CHF",
			"submit_id": "submit_stripe_second",
			"payment_form_id": "payment-form-second",
			"_": frappe._,
			**context,
		}
		return frappe.get_template(TILE).render(asked)

	def test_it_asks_for_the_carts_payment_then_for_our_page(self):
		html = self.tile()
		asked = re.findall(r"method: '([\w.]+)'", html)
		self.assertEqual(
			asked,
			[
				"webshop.controllers.payment_handler.create_payment_request",
				"payments.integrations.stripe.api.create_web_transaction",
			],
		)
		self.assertIn('quotation_id: "SAL-QTN-1"', html)
		self.assertIn("window.location.href = payment.redirect_url", html)

	def test_a_shop_with_two_accounts_pays_the_tile_that_was_pressed(self):
		self.assertIn('payment_gateway: "Stripe-Second account"', self.tile())

	def test_a_name_with_a_quote_does_not_break_out_of_the_script(self):
		html = self.tile(gateway_name="L'\"atelier</script><script>alert(1)")
		self.assertNotIn("<script>alert(1)", html)

	def test_no_card_is_typed_on_the_checkout(self):
		html = self.tile()
		for gone in ("js.stripe.com", "card-element", "createToken", "make_payment"):
			with self.subTest(gone=gone):
				self.assertNotIn(gone, html)
		config = json.loads(Path(frappe.get_app_path("webshop", "templates", "payments", "stripe.json")).read_text())
		self.assertEqual(config["required_settings"], [], "the key of the account is read by the page that needs it")

	def test_its_name_says_that_twint_is_taken_too(self):
		"""Whoever pays only by TWINT would not open « Card »: the payments app knows whether its page takes it."""
		gateway = frappe.get_doc({"doctype": "Payment Gateway", "gateway": "Stripe-_T tile"})
		gateway.insert(ignore_permissions=True)
		account = frappe.get_doc(
			{
				"doctype": "Payment Gateway Account",
				"payment_gateway": gateway.name,
				"payment_account": frappe.db.get_value("Account", {"is_group": 0, "account_type": "Bank"})
				or frappe.db.get_value("Account", {"is_group": 0}),
				"checkout_title": "Card",
			}
		).insert(ignore_permissions=True)
		frappe.db.set_single_value("Webshop Settings", "enable_checkout", 1)
		frappe.db.delete("Webshop Payment Method", {"parent": "Webshop Settings"})
		row = {"parent": "Webshop Settings", "parenttype": "Webshop Settings", "parentfield": "payment_methods"}
		frappe.get_doc(
			{"doctype": "Webshop Payment Method", **row, "payment_gateway_account": account.name}
		).db_insert()
		frappe.clear_document_cache("Webshop Settings", "Webshop Settings")
		cart = frappe.new_doc("Quotation", grand_total=39.98, rounded_total=40, currency="CHF")
		said = "payments.drivers.stripe.twint.title_of"
		with (
			as_role("Guest"),
			patch("webshop.templates.pages.checkout._document_to_pay", return_value=cart),
			patch(said, side_effect=lambda name, title, *_: f"{title} or TWINT") as asked,
		):
			(tile,) = get_payment_methods()["methods"]
		self.assertEqual(tile["title"], "Card or TWINT")
		asked.assert_called_once_with(account.name, "Card", 40, "CHF")

	def test_the_terms_are_still_accepted_first(self):
		html = self.tile()
		self.assertIn('id="terms-submit_stripe_second"', html)
		self.assertRegex(html, r'id="submit_stripe_second"\s+disabled')
