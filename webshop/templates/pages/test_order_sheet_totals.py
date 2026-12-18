# //// Neoffice — added file (no upstream equivalent). The totals card of a document's sheet (order_taxes.html) and the
# //// rule of its payment button (order.can_be_paid), read as a customer reads them: what each row says and how the rows
# //// add up. Plain documents rendered through the real template, no database row.

import re

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt, fmt_money

from webshop.templates.pages import order

TEMPLATE = "webshop/templates/includes/order/order_taxes.html"


class FakeDoc(frappe._dict):
	"""A document as the template reads it: fields, rows and get_formatted."""

	def get_formatted(self, field):
		return fmt_money(self.get(field), currency=self.currency)


def tax(description, amount, base_amount=None):
	base = amount if base_amount is None else base_amount
	return frappe._dict(
		description=description, tax_amount=amount, base_tax_amount=base, is_loyalty_points_reduction=0
	)


def render(doc):
	html = frappe.render_template(TEMPLATE, {"doc": doc})
	rows = []
	for chunk in html.split('<div class="wsp-doc-row')[1:]:
		label = chunk.split('wsp-doc-row-label">')[1].split("</span>")[0].strip()
		value = chunk.split('wsp-doc-row-value">')[1].split("</span>")[0].strip()
		rows.append((label, value))
	return rows


def amount(text):
	# the number in a formatted amount, whatever the currency symbol (« CHF », « Fr. » with its full stop, « $ ») and the grouping
	# mark of the site (the CI's site is not the clone's: its first run read « Fr. 11.20 » as 0)
	digits = re.sub(r"[’',\u202f\xa0 ]", "", text)
	found = re.search(r"-?\d+(?:\.\d+)?", digits)
	return flt(found.group(0)) if found else 0.0


class TestTheAmountReader(FrappeTestCase):
	def test_it_reads_the_number_whatever_the_symbol_and_the_grouping(self):
		# the CI's first run read « Fr. 11.20 » as 0 (the symbol's full stop): the reader of the totals cannot depend on the site
		for text, expected in (
			("CHF 11.20", 11.2),
			("Fr. 11.20", 11.2),
			("11.20 CHF", 11.2),
			("$ 8.22", 8.22),
			("CHF\u202f1’234.50", 1234.5),
			("CHF 1,234.50", 1234.5),
			("CHF -0.02", -0.02),
		):
			self.assertEqual(amount(text), expected, text)


class TestTheTotalsCardOfASheet(FrappeTestCase):
	def test_the_vat_rows_are_cleaned_and_merged_by_rate(self):
		doc = FakeDoc(
			doctype="Sales Invoice",
			currency="CHF",
			net_total=100,
			grand_total=108.1,
			taxes=[tax("22007 - TVA 8.1% - ACME", 6.0), tax("Livraison (8.1%)", 2.1)],
		)
		rows = render(doc)
		self.assertEqual([label for label, _ in rows], ["Net Total", "TVA 8.1%", "Grand Total"])
		self.assertEqual(amount(rows[1][1]), 8.1)

	def test_a_rounded_total_shows_its_rounding_row_and_is_the_total(self):
		doc = FakeDoc(
			doctype="Sales Order",
			currency="CHF",
			net_total=11.2,
			grand_total=11.22,
			rounded_total=11.2,
			rounding_adjustment=-0.02,
			disable_rounded_total=0,
			taxes=[tax("TVA 8.1%", 0.02)],
		)
		rows = render(doc)
		self.assertEqual(rows[-2][0], "Rounding Adjustment")
		self.assertEqual(amount(rows[-1][1]), 11.2)

	def test_the_tax_rows_add_up_to_the_grand_total_when_the_order_is_in_another_currency(self):
		# the rows print base_tax_amount (company currency) in the order's currency: 6.84 + 0.56 under a total of 208.22
		doc = FakeDoc(
			doctype="Sales Order",
			currency="USD",
			net_total=200,
			grand_total=208.22,
			taxes=[tax("TVA 3.8 %", 6.84 / 0.9, 6.84), tax("TVA 8.1 %", 0.56 / 0.9, 0.56)],
		)
		rows = render(doc)
		parts = sum(amount(value) for label, value in rows if label not in ("Net Total", "Grand Total"))
		self.assertAlmostEqual(200 + parts, 208.22, places=1)


class TestWhoCanBeAskedToPay(FrappeTestCase):
	def test_only_a_submitted_order_or_invoice_that_is_neither_cancelled_nor_closed(self):
		cases = [
			(("Sales Order", 1, "To Deliver and Bill"), True),
			(("Sales Order", 1, "On Hold"), True),
			(("Sales Order", 1, "Closed"), False),
			(("Sales Order", 1, "Cancelled"), False),
			(("Sales Order", 0, "Draft"), False),
			(("Sales Order", 2, "Cancelled"), False),
			(("Sales Invoice", 1, "Unpaid"), True),
			(("Sales Invoice", 2, "Cancelled"), False),
			(("Quotation", 1, "Open"), False),
		]
		for (doctype, docstatus, status), expected in cases:
			with self.subTest(doctype=doctype, docstatus=docstatus, status=status):
				doc = frappe._dict(doctype=doctype, docstatus=docstatus, status=status)
				self.assertEqual(order.can_be_paid(doc), expected)
