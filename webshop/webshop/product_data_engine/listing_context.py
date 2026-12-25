# //// Neoffice — added file (no upstream equivalent). The product listing
# //// context, shared by /all-products and /occasions: one place builds the
# //// facets, the price filters, the settings the listing script reads.

import hashlib

import frappe
from frappe import _
from frappe.utils import cint

from webshop.webshop.product_data_engine.filters import ProductFiltersBuilder
from webshop.webshop.seo.meta import LISTING_PARAMETERS
from webshop.webshop.utils import spellings


def build_listing_context(context, title, locked_field_filters=None, listing_route="/all-products"):
	"""Fill a listing page context.

	`locked_field_filters` ({fieldname: [values]}) is applied to every query
	the page makes and its facet is taken out of the sidebar: the visitor
	cannot untick it. This is how /occasions is /all-products restricted to
	second-hand units.
	"""
	# //// Neoffice — every listing of the shop comes through here: see catalogue_is_closed in website_item.py
	from webshop.webshop.doctype.website_item.website_item import refuse_a_closed_catalogue

	refuse_a_closed_catalogue()
	# //// Themes print context.title as the visible page heading and as the
	# //// last breadcrumb, and Frappe defaults it to the route name —
	# //// untranslated. A French shop read "all-products" on screen while its
	# //// browser tab said the translated title.
	context.title = title
	context.body_class = "product-page"
	# //// Neoffice — "filters in a drawer on every screen" (Webshop Settings, 2026-09-13):
	# //// the page carries a class and the stylesheet turns the sidebar into the phone's
	# //// drawer at every width; the products take the whole width.
	# //// read off the cached document: a site whose schema is a step behind (pulled, not yet
	# //// migrated) must not answer 417 on its catalogue for a display option
	if frappe.get_cached_doc("Webshop Settings").get("filters_in_drawer"):
		context.body_class += " wsp-filters-drawer"
	context.parents = [{"name": _("Home"), "route": "/"}]
	context.listing_route = listing_route
	context.locked_field_filters = locked_field_filters or {}
	# //// Neoffice — the box that narrows a facet finds a name in every way it is written (views.js)
	context.spellings_script = spellings.page_script()

	# //// (2026-09-24) the facets count inside the locked ones, and do not offer them
	# //// (ProductFiltersBuilder.scope)
	filter_engine = ProductFiltersBuilder(locked_field_filters=locked_field_filters)
	context.field_filters = filter_engine.get_field_filters()
	context.attribute_filters = filter_engine.get_attribute_filters()

	if frappe.db.get_single_value("Webshop Settings", "enable_tag_filters"):
		context.tag_filters = filter_engine.get_tag_filters()

	if frappe.db.get_single_value("Webshop Settings", "enable_price_filter"):
		context.price_filters = filter_engine.get_price_filters()

	context.product_settings = {
		"default_product_sort": frappe.db.get_single_value("Webshop Settings", "default_product_sort")
		or "relevance"
	}
	context.page_length = cint(frappe.db.get_single_value("Webshop Settings", "products_per_page")) or 20
	context.enable_stock_filter = bool(
		frappe.db.get_single_value("Webshop Settings", "enable_stock_filter")
	)
	context.stock_filter_default_checked = bool(
		frappe.db.get_single_value("Webshop Settings", "stock_filter_default_checked")
	)
	# //// A way into the second-hand page from the catalogue: the theme's menu
	# //// is the shop's own, so the listing itself says when there is
	# //// something used to see.
	# //// (2026-09-13) on every listing: the toggle sits next to the discount one everywhere
	# //// (2026-09-24) counted inside the locked facets, like every facet of the page
	context.second_hand_count = count_second_hand(locked_field_filters)
	# //// (2026-09-14) the discounted count next to the discount toggle, from a short cache
	context.discount_count = count_discounted(locked_field_filters)
	# //// (2026-09-14) a quiet way in to the quick order, next to the search box, for whoever may use it
	context.quick_order_url = quick_order_url()
	# //// (2026-10-31) and, for a reseller of the reseller catalogue, a way to start a catalogue from what the page shows
	context.catalogue_url = catalogue_url()
	# //// Neoffice — multilingual lot 1 (neoffice-maintenance#2029): the additional language of this request, which the
	# //// listing script hands back to the API (its calls carry no address). "" on a site that offers none.
	from webshop.webshop.utils.localized import content_language

	context.content_language = content_language() or ""
	context.no_cache = 1
	# //// Neoffice — 2026-09-24 (#691, D15): the listings had no canonical and no description,
	# //// and every search, facet and page of them answered as a page of its own. They now say
	# //// what they hold and name one reference address (webshop/webshop/seo/meta.py).
	from webshop.webshop.seo.meta import listing_metatags

	listing_metatags(context, title, listing_route, locked_field_filters)

	from webshop.webshop.shopping_cart.guest_cart import check_and_merge_guest_cart

	check_and_merge_guest_cart()
	# //// Neoffice — the first page on the server, once the cart is the visitor's own (a card says
	# //// "in cart"): see server_listing below (#691 lot 2). A page beyond the last one answers 404
	# //// through the page's own status: frappe renders a PageDoesNotExistError raised during the
	# //// render at the request's status, 200 (serve.handle_exception), a soft 404.
	try:
		context.listing_ssr = server_listing(listing_route, locked_field_filters=locked_field_filters)
	except frappe.PageDoesNotExistError:
		context.listing_ssr = None
		context.http_status_code = 404
		context.metatags["robots"] = "noindex, follow"
	return context


# //// Neoffice — powers the catalogue's "See second-hand items (n)" link:
# //// /occasions has no menu entry of its own (the menu is the theme's), so
# //// the listing itself says when there is something used to see
# //// (0227bfd0 "feat(occasion): une section État qui n'avale rien, expliquée, et un chemin depuis le catalogue").
def count_second_hand(locked_field_filters=None, item_group=None):
	"""Published second-hand units this site still sells (a sold unit left the catalogue), within
	a listing's locked facets and category when given (2026-09-24: a brand's page and a category
	offered "second-hand (2)" for units they do not list)."""
	from webshop.webshop.product_data_engine.catalogue_scope import visible_item_filters
	from webshop.webshop.product_data_engine.query import ProductQuery
	from webshop.webshop.utils.used_items import SECOND_HAND_CONDITIONS

	filters = visible_item_filters(locked_field_filters)
	filters["item_condition"] = ["in", list(SECOND_HAND_CONDITIONS)]
	or_filters = ProductQuery.item_group_or_filters(item_group) if item_group else []
	return len(frappe.get_all("Website Item", filters=filters, or_filters=or_filters, pluck="name"))


# //// Neoffice — added (2026-09-14): the figure next to the "discounted only" toggle. The
# //// count itself is one SQL over the listing's joins (query.count_discounted_items); here it
# //// is kept for five minutes per site and price list, and dropped by the Pricing Rule and
# //// Item Price hooks, so a catalogue view never pays the join and the figure never lags a
# //// price change by more than the cache.
DISCOUNT_COUNT_CACHE = "webshop:discount_count"
DISCOUNT_COUNT_TTL = 300


def count_discounted(locked_field_filters=None, item_group=None):
	"""Products this site sells at a discount now, within a listing's locked facets and category
	when given (2026-09-24: the toggle read "(6)" on a category holding none, and its tick
	emptied the grid)."""
	from webshop.webshop.multi_site import effective_price_list, get_current_profile_name
	from webshop.webshop.product_data_engine.query import count_discounted_items

	# one figure per listing: frappe.generate_hash ignores its text on v15, hence a digest
	scope = frappe.as_json({"item_group": item_group, "locked": locked_field_filters or {}}, indent=None)
	key = (
		f"{DISCOUNT_COUNT_CACHE}:{get_current_profile_name() or ''}:{effective_price_list() or ''}:"
		+ hashlib.sha256(scope.encode()).hexdigest()[:12]
	)
	cached = frappe.cache().get_value(key)
	if cached is not None:
		return cint(cached)
	try:
		count = count_discounted_items(locked_field_filters=locked_field_filters, item_group=item_group)
	except Exception:
		frappe.log_error("Discount count failed", frappe.get_traceback())
		return 0
	frappe.cache().set_value(key, count, expires_in_sec=DISCOUNT_COUNT_TTL)
	return count


def clear_discount_count():
	"""Every site's and every price list's figure at once: a rule or a price changed."""
	frappe.cache().delete_keys(DISCOUNT_COUNT_CACHE)



# //// Neoffice — added (2026-09-14): the quick order is offered from the catalogue, next to the
# //// search box, to whoever may fill a cart here (quick_order.api.quick_order_offered).
def quick_order_url():
	from webshop.webshop.quick_order.api import quick_order_offered

	try:
		return "/quick-order" if quick_order_offered() else ""
	except Exception:
		return ""


# //// Neoffice — added (2026-10-31, reseller catalogue lot 5b): a reseller of the reseller catalogue starts a catalogue from
# //// the category, the brands and the search of the listing in front of them. "" for everybody else, so that nothing
# //// is drawn and nothing says the feature exists (access.is_offered is the endpoints' own rule, without the raise).
def catalogue_url():
	from webshop.webshop.catalogue import access

	try:
		return "/my-catalogues" if access.is_offered() else ""
	except Exception:
		return ""


# //// Neoffice — added (2026-09-24, neoffice-maintenance#691 lot 2, D14): the first page of a
# //// listing, rendered on the server. The grid was drawn by the script alone: a crawler that runs
# //// no JavaScript (every AI crawler, and Googlebot before it renders) found no product on a
# //// category, on /all-products or on /occasions, and no link to their other pages — the pager
# //// was made of buttons. The page now carries the cards and real <a href> page links
# //// (templates/includes/listing_ssr.html); the script keeps them on screen until its own first
# //// result replaces them (views.js, drop_ssr_listing).
PAGER_WINDOW = 7


def server_listing(route, item_group=None, locked_field_filters=None):
	"""The products a listing shows first, as the script's first query finds them for a visitor
	with no preference of their own (views.js get_query_filters): the locked filters, the stock
	toggle when the shop ticks it by default, the shop's default sort, the page `?start=` asks
	for. None for a searched or filtered listing. A page beyond the last one does not exist."""
	form = frappe.form_dict
	# a searched or filtered listing stays the script's (seo.meta.LISTING_PARAMETERS)
	if any(form.get(key) for key in LISTING_PARAMETERS):
		return None
	settings = frappe.get_cached_doc("Webshop Settings")
	page_length = cint(settings.get("products_per_page")) or 20
	start = max(cint(form.get("start")), 0)
	field_filters = {key: list(values) for key, values in (locked_field_filters or {}).items()}
	if settings.get("enable_stock_filter") and settings.get("stock_filter_default_checked"):
		field_filters["in_stock"] = ["1"]
	from webshop.webshop.api import get_product_filter_data

	result = get_product_filter_data(
		{
			"field_filters": field_filters,
			"attribute_filters": {},
			"start": start,
			"item_group": item_group,
			"sort_order": settings.get("default_product_sort") or "relevance",
		}
	)
	cards = [item.get("card_html") for item in result.get("items") or [] if item.get("card_html")]
	if start and not cards:
		raise frappe.PageDoesNotExistError
	total = cint(result.get("total_count")) or len(cards)
	return frappe._dict(cards=cards, start=start, total=total, pager=pager(route, start, page_length, total))


# //// Neoffice — added (#691 lot 2): a category's sub-category pills, one answer for the page the
# //// server renders (includes/sub_categories.html) and for the listing API. The script used to
# //// insert them above its toolbar when its first result arrived, pushing the whole listing down
# //// a row (70px measured on osiris), and again after every filter change: one row more each time.
def sub_categories(item_group):
	"""The child groups a category offers as links: shown on the website, and carrying something
	this site can show. A pill promises a page of products behind it, like a card of
	/shop-by-category: a group holding nothing here (only gift cards the shop does not sell,
	only another site's items) is not offered."""
	from webshop.webshop.doctype.override_doctype.item_group import get_child_groups_for_website
	from webshop.webshop.product_data_engine.catalogue_scope import groups_carrying_items

	children = get_child_groups_for_website(item_group, immediate=True) if item_group else []
	if not children:
		return []
	carried = groups_carrying_items()
	shown = [child for child in children if carried.get(child.name)]
	# //// Neoffice — each pill carries `label`, the name as the visitor reads it (utils/localized.py,
	# //// multilingual lot 14); `name` stays what its link and the catalogue use. The page's template
	# //// and views.js (render_item_sub_categories) both read it.
	from webshop.webshop.utils.localized import label_rows

	return label_rows("Item Group", shown)


def pager(route, start, page_length, total):
	"""Links to the listing's pages, in the script's own window (views.js add_paging_section):
	previous, the first, seven around the current one, the last, next. None for one page."""
	pages = -(-total // page_length) if page_length > 0 else 0
	if pages <= 1:
		return None
	current = min(start // page_length + 1, pages)

	def href(page):
		return route if page == 1 else f"{route}?start={(page - 1) * page_length}"

	last = min(pages, max(1, current - PAGER_WINDOW // 2) + PAGER_WINDOW - 1)
	first = max(1, last - PAGER_WINDOW + 1)
	links = []
	if current > 1:
		links.append(frappe._dict(label="‹", href=href(current - 1), rel="prev", aria=_("Previous")))
	if first > 1:
		links.append(frappe._dict(label="1", href=href(1)))
		if first > 2:
			links.append(frappe._dict(gap=True))
	for page in range(first, last + 1):
		links.append(frappe._dict(label=str(page), href=href(page), current=page == current))
	if last < pages:
		if last < pages - 1:
			links.append(frappe._dict(gap=True))
		links.append(frappe._dict(label=str(pages), href=href(pages)))
	if current < pages:
		links.append(frappe._dict(label="›", href=href(current + 1), rel="next", aria=_("Next")))
	return frappe._dict(links=links, current=current, pages=pages)
