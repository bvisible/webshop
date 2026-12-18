# //// Neoffice — added file (no upstream equivalent).
"""The documents of the customer's account (18.12.2026): the card of a list and the sheet of a quote, an order or an invoice.

Jérémy, looking at the account on osiris: "des sortes de blocs shadow", "on n'a plus le même design [de la fiche
d'une commande] que celui de Commera", "les points de fidélité en bas : il ne faut pas que ça s'affiche, ça s'utilise
dans le checkout et c'est tout", "la liste des factures : problèmes d'affichage". Measured on the page: ERPNext's sheet
puts a card shadow on the whole content (`#page-order … .container.my-4`), the list printed every line's name (200
lines = a card taller than the screen), and the sheet ended with the points' entry.

The pieces are read from their files: the real page is measured by scenarios/account-one-shell.mjs of neoffice-devops."""

from datetime import datetime

import frappe
from frappe.tests.utils import FrappeTestCase

from webshop.webshop.utils import portal_rows


def read(*parts):
	with open(frappe.get_app_path("webshop", *parts)) as source:
		return source.read()


def rule(css, selector):
	"""The declarations of the first rule whose selector line is `selector` (a stylesheet of the account, nested one level)."""
	start = css.index(selector)
	return css[css.index("{", start) + 1 : css.index("}", start)]


class TestTheSheetOfADocument(FrappeTestCase):
	def test_it_has_no_shadow_ERPNext_s_card_is_taken_off_the_whole_content(self):
		scss = read("public", "scss", "webshop_account.scss")
		declarations = rule(scss, "#page-order .main-column .page-content-wrapper .container.my-4")
		self.assertRegex(declarations, r"box-shadow:\s*none")

	def test_its_actions_are_one_row_of_buttons_not_a_menu(self):
		page = read("templates", "pages", "order.html")
		self.assertNotIn("dropdown-toggle", page)
		self.assertIn("wsp-doc-actions", page)
		for kept in ('id="pay-for-order-form"', 'id="pay-for-order"', 'id="download-order-xlsx"', "/printview?doctype="):
			self.assertIn(kept, page)

	def test_it_has_a_back_link_a_title_with_its_status_and_two_cards(self):
		page = read("templates", "pages", "order.html")
		for piece in ("wsp-doc-back", "wsp-doc-title", "indicator-pill", "wsp-doc-items", "wsp-doc-recap"):
			self.assertIn(piece, page, piece)

	def test_it_names_a_line_by_its_name_not_by_its_code(self):
		page = read("templates", "pages", "order.html")
		self.assertIn('d.get("display_name") or d.item_name', page)

	def test_it_does_not_offer_the_loyalty_points(self):
		# the points are used at the checkout and nowhere else (Jérémy, 18.12.2026); the balance and the history stay in « Loyalty points »
		page = read("templates", "pages", "order.html")
		for gone in ("loyalty-point-to-redeem", "Enter Loyalty Points", "available_loyalty_points", "Available Points"):
			self.assertNotIn(gone, page, gone)
		self.assertNotIn("loyalty", read("templates", "pages", "order.js").lower())
		controller = read("templates", "pages", "order.py")
		self.assertNotIn("available_loyalty_points", controller)
		self.assertNotIn("def get_redemption_factor", controller)

	def test_the_payment_is_untouched(self):
		controller = read("templates", "pages", "order.py")
		self.assertIn("def make_payment_request", controller)
		self.assertIn("def can_be_paid", controller)

	def test_the_totals_have_their_own_rows(self):
		taxes = read("templates", "includes", "order", "order_taxes.html")
		self.assertIn("wsp-doc-total", taxes)

	def test_the_button_and_the_totals_say_what_the_request_charges(self):
		"""erpnext's get_amount asks for the rounded total less the advance: the sheet said the grand total (11.22 under a
		button that charged 11.20) and showed no rounding row, while the shop's own sheet of the same order said 11.20."""
		page = read("templates", "pages", "order.html")
		self.assertIn("rounded_total", page)
		self.assertIn("advance_paid", page)
		# an invoice's button says its amount like an order's (« Payer CHF 11.20 »), with the currency
		self.assertIn("webshop_fmt_money(doc.outstanding_amount", page)
		taxes = read("templates", "includes", "order", "order_taxes.html")
		self.assertIn("rounding_adjustment", taxes)
		self.assertIn("rounded_total", taxes)

	def test_a_description_that_says_the_name_is_not_printed_under_it(self):
		"""html2text ends its text with a line break: the description « Salt » was not the name « Salt » and both were printed."""
		page = read("templates", "pages", "order.html")
		self.assertRegex(page, r"html2text\([^\n]*\)\s*\|\s*trim")

	def test_the_terms_are_as_small_as_the_card_around_them(self):
		scss = read("public", "scss", "webshop_account.scss")
		terms = scss[scss.index(".wsp-doc-terms {") :]
		self.assertIn(":is(p, .ql-editor)", terms[:700])
		self.assertIn("font-size: inherit", terms[:700])


class TestOneCardOnEveryList(FrappeTestCase):
	"""The support request, the booking and the project are cards of the theme and of the activity app: they were drawn at the
	site's small corner (4 px), at their own (14 px), and held to 820, 860 and 760 px, while the lists of the shop and of the ERP
	were 16 px and the whole column; the quick order's recap floated on a shadow."""

	def setUp(self):
		self.scss = read("public", "scss", "webshop_account.scss")

	def test_the_card_of_every_list_has_the_shops_corner_and_no_shadow(self):
		start = self.scss.index(":is(.sup-row, .mrz-card, .mp-card) {")
		declarations = self.scss[self.scss.index("{", start) + 1 : self.scss.index("}", start)]
		self.assertIn("border-radius: calc(1rem * var(--corner-scale, 1))", declarations)
		self.assertRegex(declarations, r"box-shadow:\s*none")

	def test_the_card_of_every_list_has_the_whole_column(self):
		start = self.scss.index(".page_content :is(.nb, .mp) {")
		declarations = self.scss[self.scss.index("{", start) + 1 : self.scss.index("}", start)]
		self.assertRegex(declarations, r"max-width:\s*none")

	def test_the_buttons_of_a_sheet_have_the_corner_of_the_shops_buttons(self):
		# the shop's own fiche of an order draws its buttons at 8 px; the sheet drew them at the site's small 4 px
		start = self.scss.index(".wsp-doc-btn {")
		declarations = self.scss[self.scss.index("{", start) + 1 : self.scss.index("}", start)]
		self.assertIn("border-radius: calc(0.5rem * var(--corner-scale, 1))", declarations)

	def test_the_quick_orders_recap_floats_on_no_shadow(self):
		start = self.scss.index(".wsh-qo__recap {")
		declarations = self.scss[self.scss.index("{", start) + 1 : self.scss.index("}", start)]
		self.assertRegex(declarations, r"box-shadow:\s*none")


class TestTheCardOfAList(FrappeTestCase):
	def row(self, summary, **doc_values):
		doc = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"name": "FA-0001",
				"status": "Unpaid",
				"docstatus": 1,
				"currency": "CHF",
				"modified": datetime(2026, 12, 17, 10, 0),
				"rounded_total": 169.05,
				**doc_values,
			}
		)
		return frappe.render_template(
			read("templates", "includes", "transaction_row.html"),
			{"doc": doc, "pathname": "invoices", "row_lines": lambda doctype, name: summary},
		)

	def test_a_long_document_is_two_names_and_a_count(self):
		html = self.row({"names": ["Sel de déneigement", "Terreau"], "more": 198})
		self.assertIn("Sel de déneigement", html)
		self.assertIn("Terreau", html)
		self.assertIn("+ 198 more", html)
		self.assertEqual(html.count("Sel de déneigement"), 1, "a name is said once, not once per line")

	def test_a_short_document_has_no_count(self):
		html = self.row({"names": ["Sel de déneigement"], "more": 0})
		self.assertNotIn("more", html)

	def test_the_card_names_the_document_dates_it_gives_its_status_total_and_link(self):
		html = self.row({"names": ["Sel de déneigement"], "more": 0})
		self.assertIn("FA-0001", html)
		self.assertIn("indicator-pill", html)
		self.assertIn("169.05", html)
		self.assertIn('href="/invoices/FA-0001"', html)
		self.assertIn("web-list-item transaction-list-item", html)  # the classes the account's cards are drawn on

	def test_a_document_without_lines_is_named_by_itself(self):
		html = self.row({"names": [], "more": 0})
		self.assertIn("FA-0001", html)

	def test_the_summary_is_never_printed_whole_the_way_ERPNext_joins_it(self):
		self.assertNotIn("items_preview", read("templates", "includes", "transaction_row.html"))

	def test_the_stylesheet_does_not_unfold_what_a_row_cuts(self):
		# phase 2 had written « a row says all it has to say », which put every name of a 200-line document on the card
		scss = read("public", "scss", "webshop_account.scss")
		self.assertNotIn("nothing is cut to", scss)
		self.assertNotRegex(scss, r"\.ellipsis\s*\{[^}]*white-space:\s*normal")


class TestTheSummaryOfALongDocument(FrappeTestCase):
	def test_two_distinct_names_in_the_order_of_the_lines_and_how_many_are_left(self):
		names = ["Salt", "Bag", "Plant", "Mulch", "Soil", "Screen"] * 33 + ["Salt", "Bag"]
		self.assertEqual(portal_rows.summarise(names), {"names": ["Salt", "Bag"], "more": 4})

	def test_a_name_that_comes_back_counts_once(self):
		self.assertEqual(portal_rows.summarise(["A", "A", "A"]), {"names": ["A"], "more": 0})

	def test_a_line_without_a_name_is_not_a_name(self):
		self.assertEqual(portal_rows.summarise([None, "", "A"]), {"names": ["A"], "more": 0})

	def test_nothing_is_nothing(self):
		self.assertEqual(portal_rows.summarise([]), {"names": [], "more": 0})

	def test_the_helper_is_a_template_method_and_nothing_else_of_the_module_is(self):
		hooks = read("hooks.py")
		self.assertIn('"webshop.webshop.utils.portal_rows.row_lines"', hooks)
		self.assertNotIn('"webshop.webshop.utils.portal_rows.summarise"', hooks)

	def test_a_visitor_is_told_nothing_of_a_document(self):
		self.addCleanup(frappe.set_user, frappe.session.user)
		frappe.set_user("Guest")
		name = frappe.db.get_value("Sales Order", {"docstatus": 1}, "name")
		if not name:
			return  # a site without an order: the case is the permission's, the unit above is the rule
		self.assertEqual(portal_rows.row_lines("Sales Order", name), {"names": [], "more": 0})
