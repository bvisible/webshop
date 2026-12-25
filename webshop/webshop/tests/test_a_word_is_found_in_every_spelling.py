# //// Neoffice — added file (no upstream equivalent).
"""A word typed in the shop finds it in every way it is written: « roesti » finds « Rösti ».

The rule is the theme's, the one of the desk and of the till. GitHub's site has no theme: there ``Rule`` answers in its place
for the one word of these tests, and what is tried is that every search of the shop asks it.
"""

from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.tests.roles import as_role
from frappe.tests.utils import FrappeTestCase

from webshop import site_menu_links
from webshop.templates.pages import product_search
from webshop.webshop.assistant import tools
from webshop.webshop.catalogue import selection
from webshop.webshop.doctype.website_item.website_item import make_website_item
from webshop.webshop.partner_api import v1
from webshop.webshop.product_data_engine import listing_context
from webshop.webshop.product_data_engine.query import ProductQuery
from webshop.webshop.quick_order import api as quick_order
from webshop.webshop.tests.utils import (
	PREFIX,
	ensure_shop_settings,
	make_test_item,
	restore_webshop_settings,
	root_item_group,
)
from webshop.webshop.utils import spellings

APP = Path(frappe.get_app_path("webshop"))
DISH, OTHER, TOLD = (f"{PREFIX} SPELL {n}" for n in (1, 2, 3))
NAMES = {DISH: f"{PREFIX} Rösti maison", OTHER: f"{PREFIX} Croûte", TOLD: f"{PREFIX} Assiette"}
GROUP = f"{PREFIX} Rösti et croûtes"
BRAND = f"{PREFIX} Rösti & Cie"


class Rule:
	"""The theme's rule, for « roesti »."""

	@staticmethod
	def other_records(doctype, text, fields):
		text = text.lower()
		if "roesti" not in text:
			return []
		other = f"%{text.replace('roesti', 'rösti')}%"
		return frappe.get_all(doctype, or_filters=[[field, "like", other] for field in fields], pluck="name")


def purge():
	for doctype, filters in (
		("Website Item", {"item_code": ("in", list(NAMES))}),
		("Item", {"name": ("in", list(NAMES))}),
		("Brand", {"name": BRAND}),
		("Item Group", {"name": GROUP}),
	):
		for name in frappe.get_all(doctype, filters=filters, pluck="name"):
			frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)
	frappe.db.commit()  # nosemgrep: frappe-semgrep-rules.rules.frappe-manual-commit -- the products live across the tests


class TestAWordIsFoundInEverySpelling(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		purge()
		cls.written = ensure_shop_settings()
		frappe.get_doc(
			{
				"doctype": "Item Group",
				"item_group_name": GROUP,
				"parent_item_group": root_item_group(),
				"show_in_website": 1,
			}
		).insert(ignore_permissions=True)
		frappe.get_doc({"doctype": "Brand", "brand": BRAND}).insert(ignore_permissions=True)
		for code, name in NAMES.items():
			make_website_item(make_test_item(code, item_name=name, is_stock_item=0))
			said = "Accompagnée de roesti" if code == TOLD else "Un plat"
			frappe.db.set_value(
				"Website Item",
				{"item_code": code},
				{"web_item_name": name, "description": said, "web_long_description": said, "published": 1},
			)
		frappe.db.commit()  # nosemgrep: frappe-semgrep-rules.rules.frappe-manual-commit -- see purge

	@classmethod
	def tearDownClass(cls):
		purge()
		if cls.written:
			restore_webshop_settings(cls.written)
		super().tearDownClass()

	def setUp(self):
		if "neoffice_theme" not in frappe.get_installed_apps():
			self.enterContext(patch.object(spellings, "_rule", return_value=Rule))

	def listed(self, typed, sort_order=None):
		"""What the shop lists, on the first page; its tiles' prices are another subject."""
		with patch.object(ProductQuery, "add_display_details", lambda self, result, discounts, cart: (result, discounts)):
			found = ProductQuery().query({}, {}, search_term=typed, sort_order=sort_order)
		return [row["item_code"] for row in found["items"] if row["item_code"] in NAMES], found["total_count"]

	def test_the_listing_finds_it_in_any_order_of_the_words(self):
		for typed in (f"{PREFIX} roesti maison", f"maison roesti {PREFIX}"):
			for sort_order in (None, "new_arrivals", "price_low_to_high"):
				with self.subTest(typed=typed, sort_order=sort_order):
					self.assertEqual(self.listed(typed, sort_order), ([DISH], 1))

	def test_a_name_comes_before_a_description_however_it_is_written(self):
		frappe.db.set_value("Website Item", {"item_code": TOLD}, "ranking", 9)
		self.addCleanup(frappe.db.set_value, "Website Item", {"item_code": TOLD}, "ranking", 0)
		self.assertEqual(self.listed("roesti")[0], [DISH, TOLD])
		self.assertEqual(self.under_the_search_box("roesti"), [DISH, TOLD])

	def under_the_search_box(self, typed):
		found = product_search.product_search(typed, limit=50)["results"]
		return [row["item_code"] for row in found if row["item_code"] in NAMES]

	def test_the_search_box_finds_it_and_its_category(self):
		self.assertEqual(self.under_the_search_box(f"{PREFIX} Roesti"), [DISH])
		self.assertIn(GROUP, [row.name for row in product_search.get_category_suggestions("roesti et")["results"]])
		self.assertEqual(
			[row.item_code for row in product_search.get_product_data(f"{PREFIX} roesti")], [DISH]
		)

	def test_the_quick_order_finds_it(self):
		with patch.object(quick_order, "require_shopper"):
			found = quick_order.search_references(f"{PREFIX} roesti")
			self.assertEqual([row["item_code"] for row in found], [DISH])
			# what stands between two words is left out there, as before
			self.assertEqual(quick_order.search_references(f"{PREFIX} maison")[0]["item_code"], DISH)

	def test_the_menus_of_the_site_offer_it(self):
		self.assertEqual([row["label"] for row in site_menu_links.search_products(f"{PREFIX} roesti")], [NAMES[DISH]])
		self.assertEqual([row["value"] for row in site_menu_links.search_categories(f"{PREFIX} roesti")], [GROUP])
		self.assertEqual([row["value"] for row in site_menu_links.search_brands(f"{PREFIX} roesti")], [BRAND])

	def test_the_picker_of_a_catalogue_finds_it(self):
		self.assertEqual([row["item_code"] for row in selection.search(f"{PREFIX} roesti")], [DISH])

	def test_the_assistant_finds_it(self):
		with patch.object(tools, "_product_card", lambda row, ctx, with_details=False: row.item_code):
			ctx = frappe._dict(conversation=None, language=None)
			self.assertEqual(tools.search_products({"query": f"{PREFIX} roesti"}, ctx)["products"], [DISH])
			# word by word, when the words do not follow each other
			self.assertIn(DISH, tools.search_products({"query": "maison roesti"}, ctx)["products"])
			self.assertEqual(tools.get_product({"item_code": f"{PREFIX} roesti maison"}, ctx)["product"], DISH)

	def test_a_partner_finds_it(self):
		asked = []

		def build_rows(customer, payload, chosen, *args, **kwargs):
			asked.extend(chosen["items"])
			return frappe._dict(rows=[])

		with patch.object(v1.rows, "build_rows", side_effect=build_rows), patch.object(v1.quantity, "levels", return_value={}):
			page = v1.list_products(frappe._dict(customer=None, stock_warehouses=[]), {"search": f"{PREFIX} roesti"})
		self.assertEqual((page["total"], asked), (1, [DISH]))


class TestAPageThatNarrowsItsOwnList(FrappeTestCase):
	"""The box above the categories, the one above a long facet, the one of a reseller's choices: no question to the server."""

	PAGES = (
		("www/shop-by-category/index.html", "www/shop-by-category/index.js"),
		("www/all-products/index.html", "public/js/product_ui/views.js"),
		("templates/generators/item_group.html", "public/js/product_ui/views.js"),
		("www/my-catalogues/index.html", "www/my-catalogues/index.js"),
	)

	def test_the_page_carries_the_rule_and_its_script_asks_it(self):
		for page, script in self.PAGES:
			with self.subTest(page=page):
				self.assertIn('src="{{ spellings_script }}"', (APP / page).read_text(encoding="utf-8"))
				self.assertIn("window.neoffice?.spellings?.finder(", (APP / script).read_text(encoding="utf-8"))

	def test_the_listing_says_where_the_rule_is(self):
		for rule, address in ((type("Rule", (), {"page_script": staticmethod(lambda: "/rule.js")}), "/rule.js"), (None, None)):
			with (
				self.subTest(address=address),
				as_role("Guest"),
				patch.object(spellings, "_rule", return_value=rule),
				patch.object(listing_context, "server_listing", side_effect=frappe.PageDoesNotExistError),
				patch("webshop.webshop.shopping_cart.guest_cart.check_and_merge_guest_cart"),
			):
				context = frappe._dict(metatags={})
				listing_context.build_listing_context(context, "All Products")
				self.assertEqual(context.spellings_script, address)


class TestAShopWithoutTheTheme(FrappeTestCase):
	def test_it_searches_as_it_did(self):
		with patch.object(spellings, "_rule", return_value=None):
			self.assertEqual(spellings.written_otherwise("Website Item", "roesti", ("web_item_name",)), [])
			self.assertEqual(
				spellings.anywhere("Website Item", "roesti", ("web_item_name", "item_code")),
				[["web_item_name", "like", "%roesti%"], ["item_code", "like", "%roesti%"]],
			)
