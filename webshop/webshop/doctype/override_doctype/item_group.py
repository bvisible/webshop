import frappe
from frappe import _
from urllib.parse import quote
from frappe.utils import get_url, cint
from frappe.website.website_generator import WebsiteGenerator
from erpnext.setup.doctype.item_group.item_group import ItemGroup
from frappe.website.utils import clear_cache
from webshop.webshop.product_data_engine.filters import ProductFiltersBuilder

class WebshopItemGroup(ItemGroup, WebsiteGenerator):
	nsm_parent_field = "parent_item_group"
	website = frappe._dict(
		condition_field="show_in_website",
		template="templates/generators/item_group.html",
		no_cache=1,
		no_breadcrumbs=1,
	)

	def validate(self):
		self.make_route()
		WebsiteGenerator.validate(self)
		super(WebshopItemGroup, self).validate()

	def on_update(self):
		invalidate_cache_for(self)
		super(WebshopItemGroup, self).on_update()

	def make_route(self):
		"""Make website route"""
		if self.route:
			return

		self.route = ""
		if self.parent_item_group:
			parent_item_group = frappe.get_doc("Item Group", self.parent_item_group)

			# make parent route only if not root
			if parent_item_group.parent_item_group and parent_item_group.route:
				self.route = parent_item_group.route + "/"

		self.route += self.scrub(self.item_group_name)

		return self.route

	def on_trash(self):
		WebsiteGenerator.on_trash(self)
		super(WebshopItemGroup, self).on_trash()

	def get_context(self, context):
		# //// Neoffice — a category is a listing: see catalogue_is_closed in website_item.py
		from webshop.webshop.doctype.website_item.website_item import refuse_a_closed_catalogue

		refuse_a_closed_catalogue()
		context.show_search = True
		context.body_class = "product-page"
		# //// Neoffice — filters in a drawer on every screen (see listing_context.py)
		if frappe.get_cached_doc("Webshop Settings").get("filters_in_drawer"):
			context.body_class += " wsp-filters-drawer"
		# //// Neoffice — the second-hand toggle of the sidebar shows when the shop publishes
		# //// used units (views.js get_second_hand_filter_html, 2026-09-13).
		from webshop.webshop.product_data_engine.listing_context import count_second_hand

		# //// (2026-09-24) counted inside this category, as its grid lists it
		context.second_hand_count = count_second_hand(item_group=self.name)
		# //// Neoffice — and the discount toggle's own count (2026-09-22): the template reads
		# //// `window.discount_count` here as on /all-products, and `views.js` draws no discount
		# //// filter at all when it is 0. Only the listing context set it, so the facet had
		# //// vanished from every category page while /all-products kept it.
		from webshop.webshop.product_data_engine.listing_context import count_discounted

		context.discount_count = count_discounted(item_group=self.name)
		# //// Neoffice — the quick order offered next to the search box (2026-09-14)
		from webshop.webshop.product_data_engine.listing_context import quick_order_url

		context.quick_order_url = quick_order_url()
		# //// Neoffice — a reseller starts a catalogue from this category (reseller catalogue lot 5b)
		from webshop.webshop.product_data_engine.listing_context import catalogue_url

		context.catalogue_url = catalogue_url()
		# //// Neoffice — multilingual lot 1 (neoffice-maintenance#2029): see listing_context.py
		from webshop.webshop.utils.localized import content_language

		context.content_language = content_language() or ""
		context.page_length = (
			cint(frappe.db.get_single_value("Webshop Settings", "products_per_page")) or 6
		)
		# //// Neoffice — /product_search is a dead page that sends the visitor on to /all-products with the same
		# //// query; the link goes there directly (2026-10-25, the addresses are English).
		context.search_link = "/all-products"

		filter_engine = ProductFiltersBuilder(self.name)

		# //// Neoffice — SEO on category pages: real meta description, canonical and JSON-LD;
		# //// upstream renders a bare title (ed337ce4a3, 2026-07-06).
		# SEO: meta tags for category pages
		# //// Neoffice — 2026-09-24 (#691, D16): a group with no description of its own read
		# //// "Chaussures - <shop>", and the page had no picture to share. It now says what it
		# //// holds, from the catalogue's own scope ("Chaussures : 12 produits, dont Trailhead,
		# //// Salomon et Hoka."), and shows the group's picture or its first product's.
		from webshop.webshop.seo.meta import first_product_image, subtree_groups
		from webshop.webshop.seo.page_meta import item_group_meta

		# //// Neoffice — title and description from seo/page_meta.py, which the desk's preview
		# //// reads too: what the merchant wrote in the Search engines fields wins (#691 lot 6)
		_meta = item_group_meta(self)
		_groups = subtree_groups(self.name)
		metatags = frappe._dict(context.get("metatags") or {})
		# //// Neoffice — the description only when there is one, and a picture (see above, #691).
		metatags["title"] = _meta.title
		if _meta.description:
			metatags["description"] = _meta.description
		_image = self.get("image") or first_product_image(_groups)
		if _image:
			metatags["image"] = _image
		context.metatags = metatags
		# //// Neoffice — the shop name is a <title> matter, never a heading one: context.title
		# //// is what the site chrome prints as the H1 and as the last breadcrumb, so suffixing
		# //// it here put "Fleece | <shop>" on screen (reported 2026-09-11). The suffixed form
		# //// goes to context.html_title, which item_group.html feeds to {% block title %} —
		# //// the same split item.html got on 2026-07-06. Set once, below, where the title is
		# //// final; nothing to suffix here.

		context.field_filters = filter_engine.get_field_filters()
		context.attribute_filters = filter_engine.get_attribute_filters()
		# //// Neoffice — see above.
		
		# Add tag filters if enabled
		if frappe.db.get_single_value("Webshop Settings", "enable_tag_filters"):
			context.tag_filters = filter_engine.get_tag_filters()
			
		# Add price filters if enabled
		if frappe.db.get_single_value("Webshop Settings", "enable_price_filter"):
			context.price_filters = filter_engine.get_price_filters()
		
		# Add stock filter settings
		context.enable_stock_filter = bool(frappe.db.get_single_value("Webshop Settings", "enable_stock_filter"))
		
		# Add product settings for sort order
		context.product_settings = {
			"default_product_sort": frappe.db.get_single_value("Webshop Settings", "default_product_sort") or "relevance"
		}
		context.stock_filter_default_checked = bool(frappe.db.get_single_value("Webshop Settings", "stock_filter_default_checked"))

		# //// Neoffice — multilingual lot 1 (neoffice-maintenance#2029): the breadcrumb and the heading name the group
		# //// in the page's language; the group's name stays what every lookup uses.
		from webshop.webshop.utils.localized import label, localize_labels

		context.update(
			{
				"parents": localize_labels("Item Group", get_parent_item_groups(self.parent_item_group)),
				"title": label("Item Group", self.name),
			}
		)

		if self.slideshow:
			values = {"show_indicators": 1, "show_controls": 0, "rounded": 1, "slider_name": self.slideshow}
			slideshow = frappe.get_doc("Website Slideshow", self.slideshow)
			slides = slideshow.get({"doctype": "Website Slideshow Item"})
			for index, slide in enumerate(slides):
				values[f"slide_{index + 1}_image"] = slide.image
				values[f"slide_{index + 1}_title"] = slide.heading
				values[f"slide_{index + 1}_subtitle"] = slide.description
				values[f"slide_{index + 1}_theme"] = slide.get("theme") or "Light"
				values[f"slide_{index + 1}_content_align"] = slide.get("content_align") or "Centre"
				values[f"slide_{index + 1}_primary_action"] = slide.url

			context.slideshow = values

		context.no_breadcrumbs = False
		# //// Neoffice — the heading stays the category's own name; the browser tab gets the
		# //// shop name after it (Website Settings' app name, skipped when it is Frappe's
		# //// default). See the note in get_context above.
		context.title = _meta.heading
		# //// Neoffice — the site's one name (seo/site.py shop_name: the chrome's, per site),
		# //// the one the home page declares to Google (2026-09-24, #691), after the merchant's
		# //// own title when there is one (page_meta.with_shop_name)
		context.html_title = _meta.html_title
		context.name = self.name
		context.item_group_name = self.item_group_name

		# //// Neoffice — a visitor who signs in on a category page keeps the cart they filled as
		# //// a guest: the two carts are merged (e0435e0dd6, 2025-06-26 "Fix bug login and merge
		# //// cart").
		from webshop.webshop.shopping_cart.guest_cart import check_and_merge_guest_cart

		# Check and merge guest cart if needed
		check_and_merge_guest_cart()
		# //// Neoffice — the first page on the server, once the cart is the visitor's own: the
		# //// cards and page links a crawler reads without JavaScript, and each page its own
		# //// canonical address (#691 lot 2, D14; listing_context.server_listing).
		from webshop.webshop.product_data_engine.listing_context import server_listing
		from webshop.webshop.seo.meta import listing_canonical

		context.listing_ssr = server_listing("/" + self.route, item_group=self.name)
		context.canonical_url = listing_canonical("/" + self.route)
		# //// Neoffice — the sub-category pills come with the page, above where the script puts its
		# //// toolbar, instead of being inserted over the listing once it has loaded (#691 lot 2).
		from webshop.webshop.product_data_engine.listing_context import sub_categories

		context.sub_categories = sub_categories(self.name)

		return context

	def has_website_permission(self, ptype, user, verbose=False):
		return ptype == "read"

def get_item_for_list_in_html(context):
	# add missing absolute link in files
	# user may forget it during upload
	if (context.get("website_image") or "").startswith("files/"):
		context["website_image"] = "/" + quote(context["website_image"])

	products_template = "templates/includes/products_as_list.html"

	return frappe.get_template(products_template).render(context)


def get_parent_item_groups(item_group_name, from_item=False):
	settings = frappe.get_cached_doc("Webshop Settings")

	if settings.enable_field_filters:
		base_nav_page = {"name": _("Shop by Category"), "route": "/shop-by-category"}
	else:
		base_nav_page = {"name": _("All Products"), "route": "/all-products"}

	# //// Neoffice — the referer is read only when there IS a request: get_context() called
	# //// outside one (the product page tests do) died on "object is not bound" (#399).
	request = getattr(frappe.local, "request", None)
	if from_item and request and request.environ.get("HTTP_REFERER"):
		# base page after 'Home' will vary on Item page
		last_page = request.environ["HTTP_REFERER"].split("/")[-1].split("?")[0]  # //// Neoffice — see above
		if last_page and last_page in ("shop-by-category", "all-products"):
			base_nav_page_title = " ".join(last_page.split("-")).title()
			base_nav_page = {"name": _(base_nav_page_title), "route": "/" + last_page}

	base_parents = [
		{"name": _("Home"), "route": "/"},
		base_nav_page,
	]

	if not item_group_name:
		return base_parents

	item_group = frappe.db.get_value("Item Group", item_group_name, ["lft", "rgt"], as_dict=1)
	# //// Neoffice — upstream version-15 #379 (db.sql calls converted for broader database support): the
	# //// same lookup through the query layer, so it does not hold MariaDB-only SQL. Same rows, same order.
	parent_groups = frappe.get_all(
		"Item Group",
		filters=[["lft", "<=", item_group.lft], ["rgt", ">=", item_group.rgt], ["show_in_website", "=", 1]],
		fields=["name", "route"],
		order_by="lft asc",
	)

	return base_parents + parent_groups


def invalidate_cache_for(doc, item_group=None):
	if not item_group:
		item_group = doc.name

	for d in get_parent_item_groups(item_group):
		item_group_name = frappe.db.get_value("Item Group", d.get("name"))
		if item_group_name:
			clear_cache(frappe.db.get_value("Item Group", item_group_name, "route"))

def get_child_groups_for_website(item_group_name, immediate=False, include_self=False):
	"""Returns child item groups *excluding* passed group."""
	item_group = frappe.get_cached_value("Item Group", item_group_name, ["lft", "rgt"], as_dict=1)
	filters = {"lft": [">", item_group.lft], "rgt": ["<", item_group.rgt], "show_in_website": 1}

	if immediate:
		filters["parent_item_group"] = item_group_name

	if include_self:
		filters.update({"lft": [">=", item_group.lft], "rgt": ["<=", item_group.rgt]})

	return frappe.get_all("Item Group", filters=filters, fields=["name", "route"], order_by="name")