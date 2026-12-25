# //// Neoffice — added file (no upstream equivalent).
"""The shop's hooks on an invoice and on a payment commit nothing (maintenance#3943).

Four commits ran in the middle of somebody else's transaction. When the invoice, its submit or the payment then failed,
what was before the commit stayed: a half submitted sale, the customer's points given back, a gift card made for it, and
the buyer had already received its code by e-mail. A commit asked by a hook is recorded here, never made.
"""

import json
import traceback
from contextlib import contextmanager
from unittest import mock

import frappe
from frappe.tests.roles import as_role
from frappe.tests.utils import FrappeTestCase

from webshop.webshop.crud_events import sales_invoice as invoice_hooks
from webshop.webshop.shopping_cart import cart

MARK = "_T3943"
CARD_ITEM = f"{MARK} gift card"
BUYER = "essais+t3943@neoemail.ch"
MAKE = "frappe.core.doctype.communication.email._make"


class TestTheShopCommitsNothingInASale(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.db.savepoint("shop_sale")
		self.addCleanup(frappe.db.rollback, save_point="shop_sale")

	def row(self, doctype, name, **values):
		"""One document written as it is, its rows with it, no rule played."""
		doc = frappe.get_doc({"doctype": doctype, "name": name, **values})
		doc.db_insert()
		for child in doc.get_all_children():
			child.db_insert()
		return frappe.get_doc(doctype, name)

	@contextmanager
	def nothing_is_committed(self):
		asked = []
		with mock.patch.object(
			frappe.db,
			"commit",
			side_effect=lambda *a, **k: asked.append("".join(traceback.format_stack(limit=4)[:-2])),
		):
			yield
		self.assertEqual(asked, [], "a hook committed the transaction of the document it runs for")

	# --- the points the cart held --------------------------------------------------

	def a_cart_paid_with_points(self):
		self.row("Loyalty Program", f"{MARK} program", loyalty_program_name=f"{MARK} program")
		self.row(
			"Loyalty Point Entry",
			f"{MARK}-LPE",
			invoice_type="Quotation",
			invoice=f"{MARK}-QTN",
			loyalty_points=-100,
		)
		self.row(
			"Quotation",
			f"{MARK}-QTN",
			docstatus=1,
			loyalty_program=f"{MARK} program",
			loyalty_points=100,
			loyalty_amount=10,
			loyalty_point_entry=f"{MARK}-LPE",
		)
		return self.row(
			"Sales Order",
			f"{MARK}-SO",
			docstatus=1,
			order_type="Shopping Cart",
			items=[
				{
					"doctype": "Sales Order Item",
					"name": f"{MARK}-SO-1",
					"prevdoc_docname": f"{MARK}-QTN",
					"qty": 1,
				}
			],
		)

	def test_the_points_of_the_cart_go_with_the_invoice_or_not_at_all(self):
		order = self.a_cart_paid_with_points()
		invoice = frappe.get_doc(
			{"doctype": "Sales Invoice", "items": [{"sales_order": order.name, "qty": 1}]}
		)
		invoice.run_method = mock.Mock()  # what ERPNext computes on the invoice is not the subject
		with as_role("head_accountant"), self.nothing_is_committed():
			invoice_hooks.validate(invoice)
		self.assertEqual(
			(invoice.loyalty_points, invoice.loyalty_amount), (100, 10), "the invoice takes the points over"
		)
		self.assertFalse(frappe.db.exists("Loyalty Point Entry", f"{MARK}-LPE"), "the cart gives them up")

	def test_the_submit_of_the_invoice_is_not_committed_half_way(self):
		order = self.a_cart_paid_with_points()
		invoice = self.row(
			"Sales Invoice",
			f"{MARK}-SINV",
			docstatus=1,
			loyalty_points=100,
			items=[
				{
					"doctype": "Sales Invoice Item",
					"name": f"{MARK}-SINV-1",
					"sales_order": order.name,
					"qty": 1,
				}
			],
		)
		self.row("Loyalty Point Entry", f"{MARK}-LPE-2", invoice_type="Sales Invoice", invoice=invoice.name)
		with as_role("head_accountant"), self.nothing_is_committed():
			invoice_hooks.on_submit(invoice)
		self.assertEqual(
			frappe.db.get_value("Quotation", f"{MARK}-QTN", "loyalty_point_entry"), f"{MARK}-LPE-2"
		)

	def test_the_delete_of_a_cart_is_not_committed_by_its_points(self):
		self.a_cart_paid_with_points()
		with as_role("head_accountant"), self.nothing_is_committed():
			cart.remove_quotation_loyalty_points(frappe._dict(name=f"{MARK}-QTN"))
		self.assertFalse(frappe.db.exists("Loyalty Point Entry", f"{MARK}-LPE"))

	# --- the gift card the sale makes ----------------------------------------------

	def a_paid_sale_of_a_gift_card(self):
		self.row(
			"Customer",
			f"{MARK} buyer",
			customer_name=f"{MARK} buyer",
			portal_users=[{"doctype": "Portal User", "name": f"{MARK}-PU", "user": BUYER}],
		)
		self.row(
			"Notification",
			f"{MARK} card",
			subject="Your card",
			message="<p>{{ doc.coupon_code }}</p>",
			document_type="Coupon Code",
			channel="Email",
		)
		frappe.db.set_single_value("Webshop Settings", "gift_card_notification", f"{MARK} card")
		return self.row(
			"Sales Invoice",
			f"{MARK}-CARD",
			docstatus=1,
			customer=f"{MARK} buyer",
			currency="CHF",
			outstanding_amount=0,
			items=[
				{
					"doctype": "Sales Invoice Item",
					"name": f"{MARK}-CARD-1",
					"item_code": CARD_ITEM,
					"qty": 1,
					"rate": 73.95,
				}
			],
		)

	def test_a_gift_card_is_made_with_its_sale_and_its_mail_waits_for_the_commit(self):
		sale = self.a_paid_sale_of_a_gift_card()
		with (
			# first: on a new site it makes the account, and the test notification on a new User writes a mail
			as_role("head_accountant"),
			mock.patch.object(cart, "is_gift_card_item", side_effect=lambda code: code == CARD_ITEM),
			mock.patch.object(cart, "spend_gift_card_of_invoice"),
			mock.patch.object(cart.frappe, "enqueue") as enqueue,
			mock.patch(MAKE) as make,
			self.nothing_is_committed(),
		):
			cart.create_gift_cards_from_invoice(sale)

		make.assert_not_called()
		card = frappe.get_doc("Coupon Code", {"sales_invoice": sale.name})
		self.assertEqual((card.gift_card_amount, card.owner), (73.95, BUYER))
		minted = frappe.db.get_value("Sales Invoice Item", f"{MARK}-CARD-1", "gift_card_data")
		self.assertEqual(json.loads(minted)["codes"], [card.coupon_code])

		jobs = [
			call
			for call in enqueue.call_args_list
			if call.args[:1] == (f"{cart.__name__}.send_new_gift_card",)
		]
		self.assertEqual(len(jobs), 1)
		self.assertTrue(jobs[0].kwargs["enqueue_after_commit"])
		wanted = {key: jobs[0].kwargs[key] for key in ("card_name", "notification", "recipient", "lang")}
		self.assertEqual(wanted["card_name"], card.name)

		with mock.patch(MAKE) as make:
			cart.send_new_gift_card(**wanted)
		sent = make.call_args.kwargs
		self.assertEqual(
			(sent["recipients"], sent["name"], sent["subject"]), ([BUYER], card.name, "Your card")
		)
		self.assertIn(card.coupon_code, sent["content"])
		self.assertTrue(sent["send_email"])

	def test_a_mail_that_cannot_be_made_leaves_an_error_and_no_failed_job(self):
		with mock.patch(MAKE) as make, mock.patch.object(cart.frappe, "log_error") as logged:
			cart.send_new_gift_card(f"{MARK} no such card", f"{MARK} card", BUYER)
		make.assert_not_called()
		logged.assert_called_once()
