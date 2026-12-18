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

from webshop.templates.pages import order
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

	def test_the_two_cards_follow_the_width_of_the_sheet_not_the_screen_s(self):
		"""At 1024 px the sheet drew `304px 336px`: the screen's width said nothing of what the lines card was left once the menu column
		and the site's gutters had taken their share, and the name of a line fell to 0 px, one letter per line, 529 px tall (the
		pilot, 18.12.2026). The grid asks the width of the sheet itself (a container), and the sheet is that container."""
		scss = read("public", "scss", "webshop_account.scss")
		self.assertRegex(scss, r"\.wsp-doc-sheet\s*\{[^}]*container-type:\s*inline-size")
		grid = scss[scss.index(".wsp-doc-grid {") : scss.index(".wsp-doc-panel {")]
		self.assertRegex(grid, r"@container wsp-sheet \(min-width: 840px\)\s*\{\s*grid-template-columns: minmax\(0, 1fr\) 336px")
		self.assertNotIn("@media", grid)
		page = read("templates", "pages", "order.html")
		self.assertLess(page.index('class="wsp-doc-sheet"'), page.index('class="wsp-doc-grid"'))
		self.assertLess(page.index("wsp-doc-panel wsp-doc-recap"), page.index("end of .wsp-doc-sheet"))

	def test_a_line_is_on_two_rows_when_its_card_is_narrow_whatever_the_screen_is(self):
		"""At 768 px, with the menu beside the content, the lines card is 416 px and the name of a line was 99 px wide (on four columns it
		is the card's width less about 317 px: the quantity and the rate are one unbroken piece): the two-row line follows the width
		of the card, not the screen's, and the 480 px card of a 1440 px screen keeps its four columns (18.12.2026)."""
		scss = read("public", "scss", "webshop_account.scss")
		self.assertRegex(scss, r"\.wsp-doc-items\s*\{[^}]*container-type:\s*inline-size")
		self.assertRegex(scss, r"@container wsp-items \(max-width: 459\.98px\)\s*\{\s*\.wsp-doc-line\s*\{\s*grid-template-columns: 48px")
		# what is left of the screen's media query is the head of a panel, not the lines
		media = scss[scss.index("@media (max-width: 575.98px) {\n\t\t.wsp-doc-panel-head") :]
		self.assertNotIn("grid-template-columns: 48px", media[: media.index("}\n\t}") + 1])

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
		controller = read("templates", "pages", "order.py")
		# the amount is said once, by the controller, and the button prints it with the currency (« Payer CHF 11.20 »)
		self.assertIn("rounded_total", controller)
		self.assertIn("advance_paid", controller)
		self.assertIn("webshop_fmt_money(pay_amount", page)
		taxes = read("templates", "includes", "order", "order_taxes.html")
		self.assertIn("rounding_adjustment", taxes)
		self.assertIn("rounded_total", taxes)

	def test_a_description_is_the_words_it_says_not_markdown(self):
		"""html2text left its marks on the sheet (« **massif** », « [fiche](…) », « * un ») and ended its text with a line break (the
		description « Salt » was not the name « Salt » and both were printed): the sheet prints the words of the description."""
		page = read("templates", "pages", "order.html")
		self.assertNotIn("html2text(", page)
		self.assertIn("plain_description", page)
		self.assertIn("plain_text", read("templates", "pages", "order.py"))

	def test_the_lines_and_the_totals_say_the_documents_currency(self):
		"""A child row has no currency of its own for get_formatted: an order in dollars showed 100.00 on a line, $ 208.22 below."""
		page = read("templates", "pages", "order.html")
		self.assertNotIn('d.get_formatted("rate")', page)
		self.assertNotIn('d.get_formatted("amount")', page)
		self.assertIn("webshop_fmt_money(d.amount, currency=doc.currency)", page)

	def test_the_terms_are_as_small_as_the_card_around_them(self):
		scss = read("public", "scss", "webshop_account.scss")
		terms = scss[scss.index(".wsp-doc-terms {") :]
		self.assertIn(":is(p, .ql-editor)", terms[:700])
		self.assertIn("font-size: inherit", terms[:700])

	def test_a_title_in_the_terms_is_not_36_px_and_a_pasted_size_is_not_followed(self):
		scss = read("public", "scss", "webshop_account.scss")
		terms = scss[scss.index(".wsp-doc-terms {") : scss.index("// ---- the menu's button on a phone")]
		self.assertRegex(terms, r":is\(h1, h2, h3, h4, h5, h6\)\s*\{[^}]*font-size:\s*inherit\s*!important")
		self.assertRegex(terms, r"\*\s*\{[^}]*font-size:\s*inherit\s*!important")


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

	def test_the_card_says_the_state_its_sheet_says_and_the_date_the_sheet_says(self):
		html = self.row(
			{"names": ["Sel"], "more": 0, "status": {"title": "Expired", "color": "gray"}, "date": "2026-11-08"},
			doctype="Quotation",
			status="Open",
		)
		self.assertIn("Expired", html)
		self.assertNotIn(">Open<", html)
		self.assertIn("gray", html)
		# the quotation's own date (8 November), not the day it was last touched (17 December)
		self.assertIn(frappe.utils.global_date_format("2026-11-08"), html)
		self.assertNotIn(frappe.utils.global_date_format("2026-12-17"), html)

	def test_the_link_says_what_it_opens_and_the_card_shows_the_keyboard(self):
		html = self.row({"names": ["Sel"], "more": 0})
		self.assertNotIn(">Link<", html)
		self.assertIn('aria-label="FA-0001"', html)
		scss = read("public", "scss", "webshop_account.scss")
		self.assertRegex(scss, r"&:focus-within\s*\{[^}]*outline:\s*2px")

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
		# nothing of the lines, and nothing of the state either
		self.assertEqual(portal_rows.row_lines("Sales Order", name), {"names": [], "more": 0, "status": None, "date": None})


class TestWhatTheSheetSays(FrappeTestCase):
	"""The tester's reading of the sheet and the card of the same document (18.12.2026): two states for one invoice, a button on an
	order of 0, the markdown marks of a description."""

	def doc(self, **values):
		return frappe._dict({"doctype": "Sales Invoice", "docstatus": 1, "status": "Unpaid", **values})

	def test_a_description_is_its_words(self):
		self.assertEqual(portal_rows.plain_text("<p>Du <b>massif</b>, voir la <a href='/x'>fiche</a></p><ul><li>un</li><li>deux</li></ul>"), "Du massif, voir la fiche un deux")
		self.assertEqual(portal_rows.plain_text("<p>&amp; Fils</p>"), "& Fils")
		self.assertEqual(portal_rows.plain_text("Salt<script>alert(1)</script><style>p{}</style> bag"), "Salt bag")
		self.assertEqual(portal_rows.plain_text(None), "")

	def test_a_cancelled_document_is_cancelled_on_the_card_and_on_the_sheet(self):
		for doctype in ("Sales Invoice", "Sales Order", "Quotation"):
			state = portal_rows.portal_status(self.doc(doctype=doctype, docstatus=2, status="Cancelled"))
			self.assertEqual(state, {"title": "Cancelled", "color": "red"}, doctype)
		# a status of a cancelled document that the stored field forgot to say
		self.assertEqual(portal_rows.portal_status(self.doc(docstatus=2, status="Unpaid"))["title"], "Cancelled")

	def test_a_partly_paid_invoice_is_partly_paid(self):
		self.assertEqual(portal_rows.portal_status(self.doc(status="Partly Paid")), {"title": "Partly Paid", "color": "orange"})
		self.assertEqual(portal_rows.portal_status(self.doc(status="Paid"))["color"], "green")
		self.assertEqual(portal_rows.portal_status(self.doc(status="Overdue"))["color"], "red")

	def test_a_quotation_past_its_date_is_expired(self):
		quote = self.doc(doctype="Quotation", status="Open", valid_till="2020-01-31")
		self.assertEqual(portal_rows.portal_status(quote)["title"], "Expired")
		self.assertEqual(portal_rows.portal_status({**quote, "valid_till": "2099-01-31"})["title"], "Open")
		# a quotation the customer ordered stays ordered, whatever its date
		self.assertEqual(portal_rows.portal_status({**quote, "status": "Ordered"})["title"], "Ordered")

	def test_a_state_unknown_to_the_table_keeps_the_documents_own_colour(self):
		self.assertEqual(portal_rows.portal_status(self.doc(status="Strange", indicator_color="purple")), {"title": "Strange", "color": "purple"})
		self.assertEqual(portal_rows.portal_status(self.doc(status="")), {"title": None, "color": None})

	def test_the_amount_to_pay_is_what_is_left_not_what_was_billed(self):
		self.assertEqual(order.amount_to_pay(self.doc(outstanding_amount=87.95, grand_total=200)), 87.95)
		self.assertEqual(order.amount_to_pay(self.doc(doctype="Sales Order", grand_total=11.22, rounded_total=11.2)), 11.2)
		self.assertAlmostEqual(order.amount_to_pay(self.doc(doctype="Sales Order", grand_total=100, advance_paid=40.7)), 59.3, places=2)
		self.assertEqual(order.amount_to_pay(self.doc(doctype="Sales Order", grand_total=0)), 0)

	def test_there_is_no_button_to_pay_nothing(self):
		controller = read("templates", "pages", "order.py")
		self.assertRegex(controller, r"show_pay_button = bool\(.*pay_amount > 0")

	def test_the_sheet_reads_the_state_the_card_reads(self):
		self.assertIn("portal_status(context.doc)", read("templates", "pages", "order.py"))
		self.assertIn("state.title", read("templates", "includes", "transaction_row.html"))
		self.assertIn("status.title", read("templates", "pages", "order.html"))

	def test_the_sheet_is_a_page_of_the_account_asked_for_by_its_address_too(self):
		from webshop.webshop.shopping_cart import utils

		self.assertIn("order", utils.ACCOUNT_PAGES)

	def test_a_project_card_wraps_a_long_title_and_wears_the_body_face(self):
		scss = read("public", "scss", "webshop_account.scss")
		block = scss[scss.index(".mp-card {") :][:700]
		self.assertIn("overflow-wrap: anywhere", block)
		self.assertIn("font-family: var(--body-font", block)
