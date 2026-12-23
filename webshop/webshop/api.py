# Copyright (c) 2021, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

import json

import frappe
# //// Neoffice — _ imported for the messages our endpoints return to the buyer.
from frappe import _
from frappe.rate_limiter import rate_limit  # //// Neoffice — see get_product_price_info (#2296)
from frappe.utils import cint

from webshop.webshop.doctype.override_doctype.item_group import get_child_groups_for_website
from webshop.webshop.product_data_engine.filters import ProductFiltersBuilder
from webshop.webshop.product_data_engine.query import ProductQuery
# //// Neoffice — the discounted-products queries behind the "on sale" filter, which
# //// upstream does not have (8ba1a7ab46, 2025-06-08).
from webshop.webshop.utils.discount_query import get_discounted_items_query, get_items_with_pricing_rule_discount
from webshop.webshop.utils.import_gift_cards import import_gift_cards_from_excel, get_gift_card_import_template
from webshop.webshop.utils.site_day import site_day  # //// Neoffice — added file, see its docstring

# //// Neoffice — the cards of a listing's first row: four wide on a large screen (#691 lot 5)
FIRST_ROW = 4


# //// Neoffice — reviewed for guests (frappe's semgrep rule guest-whitelisted-method): it lists
# //// the catalogue a visitor browses, and its settings are public_settings() (#711). The type
# //// hint is what frappe checks a whitelisted argument against: the script sends JSON text.
@frappe.whitelist(allow_guest=True)  # nosemgrep: frappe-semgrep-rules.rules.security.guest-whitelisted-method
def get_product_filter_data(query_args: str | dict | None = None):
	"""
	Returns filtered products and discount filters.

	Args:
		query_args (dict): contains filters to get products list

	Query Args filters:
		search (str): Search Term.
		field_filters (dict): Keys include item_group, brand, etc.
		attribute_filters(dict): Keys include Color, Size, etc.
		start (int): Offset items by
		item_group (str): Valid Item Group
		from_filters (bool): Set as True to jump to page 1
	"""
	# //// Neoffice — "Login Required to View Products" closed the pages, and this method gave a visitor what
	# //// they list (catalogue_is_closed in website_item.py).
	from webshop.webshop.doctype.website_item.website_item import refuse_a_closed_catalogue

	refuse_a_closed_catalogue()

	if isinstance(query_args, str):
		query_args = json.loads(query_args)

	query_args = frappe._dict(query_args or {})
	# //// Neoffice — the endpoint takes the price condition, the sort order and the search
	# //// term the toolbar sends; upstream's payload has none of them (6fea19b1fe,
	# //// 2025-06-17; 3c1e847e26, 2025-06-24; d579b1c02a, 2025-12-14).
	
	# Debug logging for filter issues
	if frappe.conf.developer_mode:
		if query_args:
			if query_args.get("field_filters"):
				# Log item_group specifically
				field_filters = query_args.get("field_filters", {})
				if isinstance(field_filters, str):
					try:
						field_filters = json.loads(field_filters)
					except:
						pass

	if query_args:
		search = query_args.get("search")
		field_filters = query_args.get("field_filters", {})
		attribute_filters = query_args.get("attribute_filters", {})
		# //// Neoffice — see above (sort order, price range, infinite-scroll paging).
		sort_order = query_args.get("sort_order", "relevance")
		
		# Try to parse price_range
		price_range_param = query_args.get("price_range", {})
		if isinstance(price_range_param, str):
			try:
				price_range_param = json.loads(price_range_param)
			except json.JSONDecodeError:
				price_range_param = {}
		
		# Extract and validate price_range
		price_condition = None
		if price_range_param:
			# Handle both formats: min/max and min_price/max_price
			min_price = price_range_param.get("min") or price_range_param.get("min_price")
			max_price = price_range_param.get("max") or price_range_param.get("max_price")
			
			# Only set price_condition if we have valid numeric values
			if min_price is not None or max_price is not None:
				price_condition = {}
				if min_price is not None and str(min_price).replace('.', '').isdigit():
					price_condition["min_price"] = float(min_price)
				if max_price is not None and str(max_price).replace('.', '').isdigit():
					price_condition["max_price"] = float(max_price)
				
				# If price_condition is empty after validation, set it to None
				if not price_condition:
					price_condition = None
					
		start = cint(query_args.get("start")) if query_args.get("from_filters") else cint(
			query_args.get("start")
		)
		item_group = query_args.get("item_group")
		from_filters = query_args.get("from_filters")
	else:
		# //// Neoffice — the arguments are read defensively: a filter URL shared from a phone
		# //// arrives double-encoded, and upstream's bare unpacking raised, leaving the listing
		# //// empty with only a console error.
		search, attribute_filters, field_filters, start, item_group, from_filters = (
			None,
			None,
			None,
			0,
			None,
			None,
		)
		sort_order = "relevance"
		price_condition = None

	# if new filter is checked, reset start to show filtered items from page 1
	if from_filters:
		start = 0
# //// Neoffice — see above.

	# //// Neoffice — restored. Upstream computes the sub-categories HERE; our
	# //// rewrite of this endpoint kept only the reader below
	# //// (`result.get("sub_categories", [])`) while ProductQuery.query() never
	# //// returns that key. Every item group page therefore shipped an empty
	# //// list and product_ui/views.js render_item_sub_categories() was dead
	# //// code: no sub-category navigation on any shop of the fleet.
	# //// Neoffice — only the child groups that carry something this site shows, the same answer
	# //// the category page draws with its HTML (listing_context.sub_categories, #691 lot 2).
	from webshop.webshop.product_data_engine.listing_context import sub_categories as offered_sub_categories

	sub_categories = offered_sub_categories(item_group)

	engine = ProductQuery()
	# //// Neoffice — the discount filter is applied inside the query rather than after it:
	# //// filtering afterwards returned short pages (8ba1a7ab46, 2025-06-08).
	
	# Pass price_condition to the query
	result = engine.query(
		attribute_filters,
		field_filters,
		search_term=search,
		start=start,
		item_group=item_group,
		price_condition=price_condition,
		sort_order=sort_order
	)

	# discount filter data
	filters = {}
	# //// Neoffice — the discount facet is built from the result set.
	discounts = result.get("discounts")

	if discounts:
		# //// Neoffice — see above.
		filters["discount"] = get_discount_filters(discounts)
	
	# Get price filters based on current field filters
	# Don't include the current price range in the filter calculation
	filter_builder = ProductFiltersBuilder(item_group)
	price_filters = filter_builder.get_price_filters(field_filters, attribute_filters)
	if price_filters:
		filters["price_filters"] = price_filters

	# //// Neoffice — each item carries its tiles, rendered here by the one card macro
	# //// (utils/product_card.py); grid.js and list.js only append them.
	from webshop.webshop.doctype.webshop_settings.webshop_settings import public_settings
	from webshop.webshop.utils.product_card import attach_cards

	# //// Neoffice — a listing's first row loads at once on its first page (#691 lot 5)
	attach_cards(result.get("items"), engine.settings, eager=0 if start else FIRST_ROW)

	return {
		# //// Neoffice — the payload carries both counts (this page, and the whole result set)
		# //// so the pager and the "N of M" counter agree.
		"items": result.get("items"),
		"filters": filters,
		# //// Neoffice — the display switches the listing script reads, not the whole settings
		# //// document, which carried the assistant's endpoint and internal addresses (#711)
		"settings": public_settings(engine.settings),
		# //// Neoffice — added, to the end of the file. ▼▼▼ Endpoints upstream has no
		# //// equivalent for: prices for the search dropdown (48e2708353, 2025-03-13), the
		# //// customer's addresses for the checkout address book (3dc2779c0d, 2026-08-26),
		# //// cross-sell offers for the cart (8c29208cca, 2026-09-03) and the helpers of the
		# //// /my_addresses page (49e4068f7f, 2026-01-03). Each one re-checks that the document
		# //// belongs to the caller's party before answering. ▲▲▲
		"items_count": result.get("items_count"),
		"total_count": result.get("total_count"),
		"sub_categories": sub_categories,
	}


# //// Neoffice — removed three guest-callable endpoints that only our fork had (added in
# //// 6fea19b1fe, 2025-06-17; frappe/webshop has none of them): get_products_html_for_website,
# //// get_products_json_for_website and get_product_filter_html. Each answered 500 to every
# //// call. The first two passed `attribute_filters=` and `field_filters=` to
# //// ProductQuery.query(), which takes `attributes` and `fields` (TypeError), and the first
# //// imported a render_product_cards that does not exist. The third called
# //// ProductFiltersBuilder.get_all_filters(), which does not exist, and rendered a template
# //// that is not in the tree. No app, template or script of ours calls them; the listing is
# //// served by get_product_filter_data() above (#739).


def get_discount_filters(discounts):
	discount_filters = []
	
	# Add predefined discount ranges
	ranges = [
		(0, 10, "Up to 10%"),
		(10, 25, "10% - 25%"),
		(25, 50, "25% - 50%"),
		(50, 100, "50% and above"),
		(100, 100, "With Discount")  # Special case to show only discounted items
	]
	
	for min_val, max_val, label in ranges:
		discount_filters.append(
			{
				"label": label,
				"value": max_val,  # Use max value as the filter value
				"min_discount": min_val,
				"max_discount": max_val
			}
		)
	
	return discount_filters


# //// Neoffice — reviewed for guests (frappe's semgrep rule guest-whitelisted-method, #691 D-1,
# //// 2026-09-25): what a model's page shows anyone, its variants, and nothing that page does not
# //// show. The body is seo/variants.selector_data, on the rows the page's ProductGroup declares
# //// too. It answered for any item code, a model nobody published included, and priced every
# //// variant on the shop's list for everyone: a visitor to whom the shop hides its prices read
# //// them here, a customer with a list of their own read one price and paid another, and a shop
# //// selling beyond its stock (allow_items_not_in_stock) showed its empty variants as out of
# //// stock. The argument is typed, as the rule asks.
@frappe.whitelist(allow_guest=True)  # nosemgrep: frappe-semgrep-rules.rules.security.guest-whitelisted-method
def get_all_variants_info(item_code: str):
	"""Get all variants information for a template item (seo/variants.py selector_data)."""
	from webshop.webshop.seo.variants import selector_data

	return selector_data(item_code)  # //// Neoffice — see above (#691 D-1)


# //// Neoffice — the search bar's results are ten: fifty codes is far above it (#2296).
PRICE_INFO_MAX_ITEMS = 50


# //// Neoffice — limited, per address, and typed: one request of a visitor ran a full price resolution per
# //// element of a list only the size of the body bounded, repeated codes included. Each keystroke of a
# //// search is one call at most.
@frappe.whitelist(allow_guest=True)
@rate_limit(limit=240, seconds=60)
def get_product_price_info(items: str | list):  # permission-check: ok public prices, behind the shop's gate
	"""Get price information for multiple items.
	
	Args:
		items: List of item codes
		
	Returns:
		Dict with item codes as keys and price info as values
	"""
	if isinstance(items, str):
		items = json.loads(items)

	# //// Neoffice — each code once, a text, and no more than the search can ask for; see above.
	if not isinstance(items, list):
		return {}
	items = list(dict.fromkeys(code for code in items if isinstance(code, str)))[:PRICE_INFO_MAX_ITEMS]
	# //// Neoffice — an item the shop does not show has no price to give, a closed catalogue none at all: the
	# //// test of get_product_info_for_website (shown_in_the_shop). The staff see the rest.
	from webshop.webshop.shopping_cart.product_info import shown_in_the_shop

	items = [code for code in items if shown_in_the_shop(code)]
	if not items:
		return {}
	
	# //// Neoffice — the search bar prices straight from Item Price, without the
	# //// product_info gate: a visitor on a site that hides its prices got the tariff
	# //// through the search (neoffice-maintenance#273). Same rule as everywhere else.
	from webshop.webshop.doctype.webshop_settings.webshop_settings import get_shopping_cart_settings

	settings = get_shopping_cart_settings()
	if not settings.show_price or (frappe.session.user == "Guest" and settings.hide_price_for_guest):
		return {}

	# Get price list from settings
	# //// Neoffice multi-site — the site's price list wins (product search).
	from webshop.webshop.multi_site import effective_price_list

	price_list = effective_price_list()
	if not price_list:
		return {}
	
	# Get currency
	currency = frappe.db.get_value("Price List", price_list, "currency")
	
	result = {}
	
	# Get prices for all items in a single query
	prices = frappe.db.sql("""
		SELECT 
			ip.item_code,
			ip.price_list_rate
		FROM `tabItem Price` ip
		WHERE ip.item_code IN %(items)s
		AND ip.price_list = %(price_list)s
		AND ip.selling = 1
		AND ip.price_list_rate > 0
		ORDER BY ip.item_code
	""", {"items": items, "price_list": price_list}, as_dict=True)
	
	# Create a dict for quick lookup
	price_map = {p.item_code: p.price_list_rate for p in prices}
	
	# Get pricing rules if any
	from erpnext.utilities.product import get_price

	# //// Neoffice — here, not under the `if` below: the import made the name local to the function, and the
	# //// `else` of an item priced with no rule died on an UnboundLocalError.
	from webshop.webshop.utils.utils import format_currency_value

	for item_code in items:
		# Get base price
		base_price = price_map.get(item_code, 0)

		if base_price:
			# Get website_warehouse for Pricing Rule matching
			website_warehouse = frappe.db.get_value(
				"Website Item", {"item_code": item_code}, "website_warehouse"
			)
			# Get price with pricing rules
			price_obj = get_price(
				item_code,
				price_list,
				customer_group=frappe.db.get_single_value("Webshop Settings", "default_customer_group"),
				company=frappe.db.get_single_value("Webshop Settings", "company"),
				qty=1,
				warehouse=website_warehouse
			)
			
			if price_obj:
				# //// Neoffice — format_currency_value is imported above the loop
				formatted_price = format_currency_value(
					price_obj.get("price_list_rate") or base_price,
					currency=currency
				)
				
				result[item_code] = {
					"price_list_rate": price_obj.get("price_list_rate") or base_price,
					"formatted_price": formatted_price
				}
				
				# Add discount info if applicable
				if price_obj.get("discount_percent"):
					result[item_code]["discount"] = f"{price_obj.get('discount_percent')}% OFF"
					result[item_code]["formatted_mrp"] = format_currency_value(base_price, currency=currency)
			else:
				# No pricing rule, use base price
				result[item_code] = {
					"price_list_rate": base_price,
					"formatted_price": format_currency_value(base_price, currency=currency)
				}
		else:
			# No price found
			result[item_code] = {
				"price_list_rate": 0,
				"formatted_price": ""
			}
	
	return result


@frappe.whitelist(allow_guest=True)
def get_guest_redirect_on_action():
	return frappe.db.get_single_value("Webshop Settings", "redirect_on_action")


@frappe.whitelist(allow_guest=True)
def get_all_guest_product_info():
	# Get Cart via Cookies
	from webshop.webshop.shopping_cart.cart import get_cart_quotation

	cart_quotation = get_cart_quotation()
	
	# Return both wishlist and cart items
	return {
		"cart_items": {
			d.item_code: d.qty for d in cart_quotation.items
		} if cart_quotation else {},
		"wishlisted_items": []  # Guest users don't have wishlists
	}


@frappe.whitelist()
def get_all_product_info():
	"""Get all product info for logged in user - cart items and wishlisted items."""
	# Get all Cart Items
	from webshop.webshop.shopping_cart.cart import get_cart_quotation
	
	cart_quotation = get_cart_quotation()
	
	# Get all wishlist items
	from webshop.webshop.doctype.wishlist.wishlist import get_wished_items_dict
	
	wishlisted_items = get_wished_items_dict() or {}

	# Return both
	return {
		"cart_items": {
			d.item_code: d.qty for d in cart_quotation.items
		} if cart_quotation else {},
		"wishlisted_items": wishlisted_items
	}


@frappe.whitelist(allow_guest=True)
def get_item_groups_html(item_group=None):
	from webshop.webshop.shopping_cart.cart import get_party
	
	# Get child item groups
	if item_group:
		item_groups = get_child_groups_for_website(item_group, immediate=True)
	else:
		# Get root level item groups  
		item_groups = frappe.get_all(
			"Item Group",
			filters={
				"parent_item_group": ["in", ["All Item Groups", ""]],
				"show_in_website": 1
			},
			fields=["name", "route", "website_title", "item_group_name"],
			order_by="weightage desc, item_group_name"
		)
	
	html = frappe.render_template(
		"templates/includes/products/item_group_grid.html",
		{"item_groups": item_groups}
	)
	
	return html


@frappe.whitelist(allow_guest=True)
def get_variant_grid(template_item_code):
	"""
	Get all variants of a template item for grid display.
	
	Args:
		template_item_code: Item code of the template/parent item
		
	Returns:
		Dict containing variants info and attributes for grid display
	"""
	from frappe.utils import cint
	from webshop.webshop.shopping_cart.product_info import get_product_info_for_website
	
	# Check if item exists and is a template
	template_item = frappe.get_cached_doc("Item", template_item_code)
	if not template_item.has_variants:
		return {"error": "Item is not a template"}
	
	# Get all variants
	variants = frappe.get_all(
		"Item",
		filters={
			"variant_of": template_item_code,
			"disabled": 0,
			"has_variants": 0
		},
		fields=["name", "item_code", "item_name"]
	)
	
	if not variants:
		return {"variants": [], "attributes": []}
	
	# Get attributes for this template
	attributes = frappe.get_all(
		"Item Variant Attribute",
		filters={"parent": template_item_code},
		fields=["attribute"],
		order_by="idx"
	)
	
	attributes_list = [attr.attribute for attr in attributes]
	
	# Get attribute values for all variants
	variants_info = []
	for variant in variants:
		variant_attributes = frappe.get_all(
			"Item Variant Attribute",
			filters={"parent": variant.item_code},
			fields=["attribute", "attribute_value"]
		)
		
		# Create attribute dict
		attr_dict = {
			attr.attribute: attr.attribute_value 
			for attr in variant_attributes
		}
		
		# Get product info including price
		product_info = get_product_info_for_website(
			variant.item_code, 
			skip_quotation_creation=True
		).get("product_info", {})
		
		# Check if variant is published
		is_published = frappe.db.get_value(
			"Website Item",
			{"item_code": variant.item_code},
			"published"
		)
		
		# Build variant info
		variant_info = {
			"item_code": variant.item_code,
			"item_name": variant.item_name,
			"attributes": attr_dict,
			"in_stock": product_info.get("in_stock", 0),
			"stock_qty": product_info.get("stock_qty", 0),
			"price": product_info.get("price"),
			"published": cint(is_published)
		}
		
		# Only add basic info for unpublished variants
		if not is_published:
			variant_info = {
				"item_code": variant.item_code,
				"item_name": variant.item_name,
				"attributes": attr_dict,
				"published": 0,
				"price": None,
				"in_stock": 0,
				"stock_qty": 0
			}
		
		variants_info.append(variant_info)
	
	# Calculate price range
	price_range = calculate_price_range(variants_info)
	
	return {
		"variants": variants_info,
		"attributes": attributes_list,
		"template_item": template_item.name,
		"price_range": price_range
	}


def calculate_price_range(variants):
	"""Calculate min and max price from all variants that have prices."""
	prices = []
	currency = None
	
	for variant in variants:
		if variant.get("price") and variant["price"].get("price_list_rate"):
			prices.append(variant["price"]["price_list_rate"])
			if not currency and variant["price"].get("currency"):
				currency = variant["price"]["currency"]
	
	if not prices:
		return None
	
	min_price = min(prices)
	max_price = max(prices)
	
	# Format prices
	from webshop.webshop.utils.utils import format_currency_value
	
	if min_price == max_price:
		return {
			"formatted": format_currency_value(min_price, currency=currency),
			"min": min_price,
			"max": max_price,
			"currency": currency
		}
	else:
		return {
			"formatted": f"{format_currency_value(min_price, currency=currency)} - {format_currency_value(max_price, currency=currency)}",
			"min": min_price,
			"max": max_price,
			"currency": currency
		}


@frappe.whitelist(allow_guest=True)
def get_discounted_products(item_group=None, limit=20, offset=0):
	"""
	Get products that have active discounts.
	
	This API uses an optimized query to fetch only products with discounts,
	either through pricing rules or price list differences.
	
	Args:
		item_group: Filter by specific item group
		limit: Number of items to return (default 20, max 100)
		offset: Pagination offset
		
	Returns:
		Dict with:
		- items: List of discounted products
		- total_count: Total number of discounted products
		- has_more: Boolean indicating if more results exist
	"""
	# Validate and sanitize inputs
	limit = min(int(limit or 20), 100)  # Cap at 100 items
	offset = int(offset or 0)
	
	# Get webshop settings
	settings = frappe.get_cached_doc("Webshop Settings")
	if not settings.enabled:
		return {"items": [], "total_count": 0, "has_more": False}
	
	# Build filters
	filters = {"published": 1}
	if item_group:
		filters["item_group"] = item_group
	
	# Execute optimized query
	items = get_discounted_items_query(
		price_list=settings.price_list,
		company=settings.company,
		customer_group=settings.default_customer_group,
		filters=filters,
		limit=limit + 1,  # Fetch one extra to check if more exist
		offset=offset
	)
	
	# Check if there are more items
	has_more = len(items) > limit
	if has_more:
		items = items[:limit]  # Remove the extra item
	
	# Add formatted prices and additional info
	from webshop.webshop.shopping_cart.product_info import get_product_info_for_website
	
	for item in items:
		# Get full product info
		product_info = get_product_info_for_website(item.item_code, skip_quotation_creation=True).get("product_info", {})
		
		# Add price info
		if product_info.get("price"):
			item.update({
				"formatted_price": product_info["price"].get("formatted_price"),
				"formatted_mrp": product_info["price"].get("formatted_mrp"),
				"currency": product_info["price"].get("currency")
			})
			prefix_from_when_several_offers(item)
		
		# Add stock info if enabled
		if settings.show_stock_availability and product_info:
			item.update({
				"in_stock": product_info.get("in_stock", False),
				"on_backorder": product_info.get("on_backorder", False)
			})
		
		# Format discount display
		if item.get("discount_percent"):
			item["formatted_discount"] = f"{int(item.discount_percent)}% OFF"
	
	return {
		"items": items,
		"total_count": len(items),
		"has_more": has_more
	}


@frappe.whitelist(allow_guest=True)
def get_promotional_products(limit=10):
	"""
	Get products with active promotional pricing rules.
	Useful for homepage promotional sections.
	
	Args:
		limit: Number of items to return (default 10, max 50)
		
	Returns:
		List of products with promotional discounts
	"""
	# Validate input
	limit = min(int(limit or 10), 50)
	
	# Get webshop settings
	settings = frappe.get_cached_doc("Webshop Settings")
	if not settings.enabled:
		return []
	
	# Get promotional items
	items = get_items_with_pricing_rule_discount(
		price_list=settings.price_list,
		company=settings.company,
		customer_group=settings.default_customer_group,
		limit=limit
	)
	
	# Add formatted prices
	from webshop.webshop.shopping_cart.product_info import get_product_info_for_website
	
	for item in items:
		# Get full product info
		product_info = get_product_info_for_website(item.item_code, skip_quotation_creation=True).get("product_info", {})
		
		# Add price info
		if product_info.get("price"):
			item.update({
				"formatted_price": product_info["price"].get("formatted_price"),
				"formatted_mrp": product_info["price"].get("formatted_mrp"),
				"currency": product_info["price"].get("currency")
			})
			prefix_from_when_several_offers(item)
		
		# Format discount display
		if item.get("effective_discount_percent"):
			item["formatted_discount"] = f"{int(item.effective_discount_percent)}% OFF"
		
		# Add promotion end date if available
		if item.get("valid_upto"):
			from frappe.utils import formatdate
			item["promotion_ends"] = formatdate(item.valid_upto)
	
	return items


# //// Neoffice — `price_list` is kept for the page that still sends it (views.js, always empty since #711)
# //// and is not read: any list named by the caller came back, a reseller's tariff or another customer's
# //// (#2296).
@frappe.whitelist(allow_guest=True)
# permission-check: ok public prices of the shop's own list, behind its gate
def get_discount_items_preview(limit: int | str = 20, price_list: str | None = None):
	"""Endpoint optimized to quickly retrieve items with discount"""
	# //// Neoffice — the gate and the list of every price of the shop, see below
	from webshop.webshop.doctype.webshop_settings.webshop_settings import get_shopping_cart_settings
	from webshop.webshop.multi_site import effective_price_list
	from webshop.webshop.shopping_cart.cart import get_party
	
	limit = min(int(limit or 20), 50)  # Max 50 items
	
	# Get settings
	settings = frappe.get_cached_doc("Webshop Settings")
	if not settings.enabled:
		return []

	# //// Neoffice — the gate of get_product_price_info and the list every price of the shop comes from: a
	# //// shop that hides its prices from visitors showed them here, and a site's tariff has its own rule
	# //// (effective_price_list).
	shop = get_shopping_cart_settings()
	if not shop.show_price or (frappe.session.user == "Guest" and shop.hide_price_for_guest):
		return []
	price_list = effective_price_list()

	if not price_list:
		return []
	
	# //// Neoffice multi-site: scope to the current site (also keys the cache per site)
	from webshop.webshop.multi_site import get_current_profile_name, site_sql_condition
	_site_cond = site_sql_condition("wi")

	# Use user cache
	# //// Neoffice — multilingual lot 1: the language is part of the key (empty in the site's own language)
	from webshop.webshop.utils.localized import cache_suffix, localize_rows

	cache_key = f"discount_preview:{frappe.session.user}:{get_current_profile_name() or 'all'}:{price_list}:{limit}{cache_suffix()}"
	cached = frappe.cache().get_value(cache_key)
	if cached:
		return cached
	
	# Simplified query for preview
	party = get_party()
	customer = party.name if party else None
	
	# Query with CTE for better performance
	items = frappe.db.sql(f"""
		WITH discount_items AS (
			SELECT 
				wi.name, wi.item_code, wi.web_item_name,
				wi.thumbnail, wi.route, wi.website_image,
				wi.short_description,
				GREATEST(
					COALESCE(
						(SELECT MAX(pr.discount_percentage)
						 FROM `tabPricing Rule Item Code` pri
						 INNER JOIN `tabPricing Rule` pr ON pr.name = pri.parent
						 WHERE pri.item_code = wi.item_code
						 AND pr.disable = 0
						 AND pr.selling = 1
						 AND pr.discount_percentage > 0
						 -- //// Neoffice — a rule reserved for a customer or a group is nobody else's to read (#2296)
						 AND IFNULL(pr.applicable_for, '') = ''
						 -- //// Neoffice — the day of the site, not the server's (utils/site_day.py)
						 AND (pr.valid_from IS NULL OR pr.valid_from <= {site_day()})
						 AND (pr.valid_upto IS NULL OR pr.valid_upto >= {site_day()})
						), 0
					),
					CASE 
						WHEN ip_mrp.price_list_rate > 0 AND ip.price_list_rate > 0 
						     AND ip_mrp.price_list_rate > ip.price_list_rate
						THEN ((ip_mrp.price_list_rate - ip.price_list_rate) / ip_mrp.price_list_rate * 100)
						ELSE 0
					END
				) as discount_percent,
				ip.price_list_rate,
				ip_mrp.price_list_rate as mrp
			FROM `tabWebsite Item` wi
			LEFT JOIN `tabItem Price` ip ON ip.item_code = wi.item_code 
				AND ip.price_list = %(price_list)s
				AND ip.selling = 1
				-- //// Neoffice — the day of the site, not the server's (utils/site_day.py)
				AND (ip.valid_from IS NULL OR ip.valid_from <= {site_day()})
				AND (ip.valid_upto IS NULL OR ip.valid_upto >= {site_day()})
			LEFT JOIN `tabItem Price` ip_mrp ON ip_mrp.item_code = wi.item_code
				AND ip_mrp.price_list = %(mrp_price_list)s
				AND ip_mrp.selling = 1
				-- //// Neoffice — the day of the site, not the server's (utils/site_day.py)
				AND (ip_mrp.valid_from IS NULL OR ip_mrp.valid_from <= {site_day()})
				AND (ip_mrp.valid_upto IS NULL OR ip_mrp.valid_upto >= {site_day()})
			-- //// Neoffice — a sold used unit is out of the catalogue: every surface shows what the listing shows (2026-09-14)
			WHERE wi.published = 1 AND wi.sold = 0{_site_cond}
		)
		SELECT * FROM discount_items
		WHERE discount_percent > 0
		ORDER BY discount_percent DESC, name
		LIMIT %(limit)s
	""", {
		'price_list': price_list,
		'mrp_price_list': getattr(settings, 'mrp_price_list', price_list) or price_list,
		'limit': limit
	}, as_dict=True)
	
	# Format prices
	from webshop.webshop.utils.utils import format_currency_value
	currency = frappe.db.get_value("Company", settings.company, "default_currency") if settings.company else "USD"
	
	for item in items:
		if item.get("price_list_rate"):
			item["formatted_price"] = format_currency_value(item.price_list_rate, currency=currency)
			prefix_from_when_several_offers(item)
			if item.get("mrp") and item.mrp > item.price_list_rate:
				item["formatted_mrp"] = format_currency_value(item.mrp, currency=currency)
			if item.get("discount_percent"):
				item["discount"] = f"{int(item.discount_percent)}% OFF"
		
		# Clean up fields
		for field in ["price_list_rate", "mrp"]:
			if field in item:
				del item[field]
	
	# //// Neoffice — multilingual lot 1: translated before the cache write, so each language's entry holds its own text
	localize_rows("Website Item", items, ["web_item_name", "short_description"])

	# Cache for 5 minutes
	frappe.cache().set_value(cache_key, items, expires_in_sec=300)
	return items


@frappe.whitelist()
def import_gift_cards(file_content=None, dry_run=False):
	"""API endpoint to import gift cards from Excel file"""
	return import_gift_cards_from_excel(file_content, dry_run)


@frappe.whitelist()
def download_gift_card_template():
	"""API endpoint to download gift card import template"""
	return get_gift_card_import_template()


@frappe.whitelist()
def clear_webshop_cache():
	"""
	Manually clear all webshop caches.

	Requires System Manager role.
	Clears carousel cache, product price cache, discount cache, etc.

	Returns:
		dict: Status and message
	"""
	if "System Manager" not in frappe.get_roles():
		frappe.throw(_("Only System Manager can clear webshop cache"))

	try:
		# Clear carousel cache
		from webshop.webshop.utils.carousel_cache import CarouselCacheManager
		cache_manager = CarouselCacheManager()
		cache_manager.clear_cache()

		# Clear promotion cache
		cache_manager.clear_promotion_cache()

		# Clear brand carousel cache
		try:
			from webshop.webshop.utils.brand_carousel_helper import clear_brand_carousel_cache
			clear_brand_carousel_cache()
		except ImportError:
			pass

		# Clear product price caches
		cache_keys = frappe.cache().get_keys("discount_preview:*")
		for key in cache_keys:
			frappe.cache().delete_value(key)

		cache_keys = frappe.cache().get_keys("product_info:*")
		for key in cache_keys:
			frappe.cache().delete_value(key)

		cache_keys = frappe.cache().get_keys("webshop_item:*")
		for key in cache_keys:
			frappe.cache().delete_value(key)

		frappe.logger().info("Webshop cache manually cleared by " + frappe.session.user)

		return {
			"status": "success",
			"message": _("Webshop cache cleared successfully")
		}

	except Exception as e:
		frappe.log_error(f"Error clearing webshop cache: {str(e)}", "Webshop Cache Clear Error")
		return {
			"status": "error",
			"message": str(e)
		}


# Address Management API

# //// Neoffice — fleet custom fields of the Address the customer edits from the shop's address book:
# //// the name printed on documents, « to the attention of », the delivery instructions
# //// (maintenance#1032). Read and written only where the site has them.
PORTAL_ADDRESS_EXTRA_FIELDS = ("company", "to_the_attention_of", "neo_delivery_instructions")
_PARTY_DOCTYPES = ("Customer", "Supplier", "Lead", "Prospect")


def _refuse_shared_address(address, party):
	"""//// Neoffice — an address the customer changes or deletes from the shop must be theirs alone: one
	//// also linked to another party (a property manager's, a supplier's) would change for that party too
	//// (maintenance#1032)."""
	for link in address.links:
		if link.link_doctype in _PARTY_DOCTYPES and not (
			link.link_doctype == party.doctype and link.link_name == party.name
		):
			frappe.throw(_("This address is also used by another account: please contact us to change it."))


@frappe.whitelist()
# //// Neoffice — typed, like its two neighbours below (#2296).
def get_address(address_name: str):  # permission-check: ok refused unless linked to the caller's party
	"""Get address details for editing"""
	from webshop.webshop.shopping_cart.cart import get_party

	if frappe.session.user == "Guest":
		frappe.throw(_("Please login to continue"))

	party = get_party()
	if not party:
		frappe.throw(_("No customer account found"))

	# Check if address belongs to this customer
	address = frappe.get_doc("Address", address_name)
	is_linked = False
	for link in address.links:
		if link.link_doctype == "Customer" and link.link_name == party.name:
			is_linked = True
			break

	if not is_linked:
		frappe.throw(_("Address not found or access denied"))

	# //// Neoffice — built in `out`, not returned at once, so the address book's print and delivery fields can be
	# //// added below; upstream returns this dict as it stands (maintenance#1032).
	out = {
		"name": address.name,
		"address_title": address.address_title,
		"address_line1": address.address_line1,
		"custom_house_number": address.get("custom_house_number"),
		"address_line2": address.address_line2,
		"city": address.city,
		"state": address.state,
		"country": address.country,
		"pincode": address.pincode,
		"phone": address.phone,
		"email_id": address.email_id,
		"is_primary_address": address.is_primary_address,
		"is_shipping_address": address.is_shipping_address
	}
	# //// Neoffice — the print and delivery fields of the address book (maintenance#1032).
	for field in PORTAL_ADDRESS_EXTRA_FIELDS:
		if address.meta.has_field(field):
			out[field] = address.get(field)
	return out


# //// Neoffice — POST only, and typed: this commits on its own, so a link in a page or a mail rewrote the
# //// customer's address, and the next delivery went where the link said (#2296).
@frappe.whitelist(methods=["POST"])
# permission-check: ok refused unless linked to the caller's party alone
def update_address(address_name: str, address_data: str | dict):
	"""Update an existing address"""
	from webshop.webshop.shopping_cart.cart import get_party

	if frappe.session.user == "Guest":
		frappe.throw(_("Please login to continue"))

	party = get_party()
	if not party:
		frappe.throw(_("No customer account found"))

	# Parse address data if string
	if isinstance(address_data, str):
		address_data = json.loads(address_data)

	# Check if address belongs to this customer
	address = frappe.get_doc("Address", address_name)
	is_linked = False
	for link in address.links:
		if link.link_doctype == "Customer" and link.link_name == party.name:
			is_linked = True
			break

	if not is_linked:
		frappe.throw(_("Address not found or access denied"))

	# //// Neoffice — an address another account shares is not changed from the shop: it would change for that
	# //// account too (maintenance#1032).
	_refuse_shared_address(address, party)

	# Update address fields
	address.address_title = address_data.get("address_title")
	address.address_line1 = address_data.get("address_line1")
	address.custom_house_number = address_data.get("custom_house_number")
	address.address_line2 = address_data.get("address_line2")
	address.city = address_data.get("city")
	address.state = address_data.get("state")
	address.country = address_data.get("country")
	address.pincode = address_data.get("pincode")
	address.phone = address_data.get("phone")
	address.email_id = address_data.get("email_id")
	address.is_primary_address = address_data.get("is_primary_address", 0)
	address.is_shipping_address = address_data.get("is_shipping_address", 0)
	# //// Neoffice — only what the form sent: an older page that does not know these fields must not
	# //// empty them (maintenance#1032).
	for field in PORTAL_ADDRESS_EXTRA_FIELDS:
		if field in address_data and address.meta.has_field(field):
			address.set(field, address_data.get(field))

	# //// Neoffice — saved past the role's rules, like delete_address below: the Customer role may only
	# //// write an address it created (if_owner), so an address the office or the till made for the
	# //// customer could not be changed from the shop (PermissionError, maintenance#1032). The link to
	# //// the caller's own customer, checked above, is this endpoint's permission.
	address.save(ignore_permissions=True)

	# Update customer's primary address if needed
	if address.is_primary_address:
		from frappe.contacts.doctype.address.address import get_address_display
		customer = frappe.get_doc("Customer", party.name)
		customer.customer_primary_address = address.name
		customer.primary_address = get_address_display(address.name)
		customer.save(ignore_permissions=True)

	frappe.db.commit()

	return {"success": True, "message": _("Address updated successfully")}


# //// Neoffice — POST only, and typed: see update_address.
@frappe.whitelist(methods=["POST"])
def delete_address(address_name: str):  # permission-check: ok refused unless the caller's party's alone
	"""Delete an address if it belongs to the current user's customer"""
	from webshop.webshop.shopping_cart.cart import get_party

	if frappe.session.user == "Guest":
		frappe.throw(_("Please login to continue"))

	party = get_party()
	if not party:
		frappe.throw(_("No customer account found"))

	# Check if address belongs to this customer
	address = frappe.get_doc("Address", address_name)
	is_linked = False
	for link in address.links:
		if link.link_doctype == "Customer" and link.link_name == party.name:
			is_linked = True
			break

	if not is_linked:
		frappe.throw(_("Address not found or access denied"))

	# //// Neoffice — nor deleted from the shop when another account shares it: the address would go for that
	# //// account too (maintenance#1032).
	_refuse_shared_address(address, party)

	# Check if address is used in any pending quotations
	quotations = frappe.get_all(
		"Quotation",
		filters={
			"party_name": party.name,
			"docstatus": 0,
			"customer_address": address_name
		}
	)
	if quotations:
		# Clear address from quotations first
		for q in quotations:
			frappe.db.set_value("Quotation", q.name, "customer_address", None)

	quotations_shipping = frappe.get_all(
		"Quotation",
		filters={
			"party_name": party.name,
			"docstatus": 0,
			"shipping_address_name": address_name
		}
	)
	if quotations_shipping:
		for q in quotations_shipping:
			frappe.db.set_value("Quotation", q.name, "shipping_address_name", None)

	# Delete the address (ignore_permissions because we already verified ownership via customer link)
	frappe.delete_doc("Address", address_name, ignore_permissions=True)
	frappe.db.commit()

	return {"success": True, "message": _("Address deleted successfully")}

@frappe.whitelist(allow_guest=True)
def get_cart_recommendations(item_codes=None, limit=4):
	"""Frequently-bought-together suggestions for the cart drawer.

	Takes the cart's item codes and returns up to `limit` related products
	(pre-computed from 6 months of sales), excluding what's already in the cart.
	"""
	import json as _json

	from webshop.webshop.utils.frequently_bought_together import get_frequently_bought_together

	if isinstance(item_codes, str):
		try:
			item_codes = _json.loads(item_codes or "[]")
		except ValueError:
			item_codes = []
	item_codes = [c for c in (item_codes or []) if c][:10]
	if not item_codes:
		return []

	limit = min(int(limit or 4), 8)
	seen, out = set(item_codes), []
	for code in item_codes:
		for it in get_frequently_bought_together(code, limit=limit):
			if it.item_code in seen:
				continue
			seen.add(it.item_code)
			out.append({
				"item_code": it.item_code,
				"name": it.web_item_name,
				"route": it.route,
				"image": it.website_image or it.thumbnail or "",
				"price": it.get("formatted_price") or "",
			})
			if len(out) >= limit:
				return _localize_suggestions(out)
	return _localize_suggestions(out)


def _localize_suggestions(out):
	# //// Neoffice — multilingual lot 5: the drawer's suggestions are named in the language of the page
	from webshop.webshop.utils.localized import localize_items

	for row in out:
		row["web_item_name"] = row["name"]
	localize_items(out, ("web_item_name",))
	for row in out:
		row["name"] = row.pop("web_item_name")
	return out

def prefix_from_when_several_offers(item: dict) -> None:
	# //// Neoffice — docstring translated from French to English, no logic change (4b068b5016 "chore(rule-00): the comments, the docstrings and the last French label leave French behind")
	"""Prefixes "from" onto the price ("from CHF 90.–") when the item sells at several prices.

	🔴 A course sold at 90 or 140 depending on access duration showed "CHF 90.00"
	on its tile: the lowest price presented as THE price, and the customer
	found out the rest on the item page.

	Placed HERE, on `formatted_price`, and not in the templates: the grid, the
	list and the search each have their own JavaScript rendering, and the server
	is the only place all three share.

	Silent if the training app isn't there: a shop with no courses must not
	depend on it.
	"""
	if not item.get("formatted_price"):
		return
	try:
		from lms.lms.neoffice_commerce import course_offer_count
	except ImportError:
		return
	if course_offer_count(item.get("item_code")) > 1:
		item["formatted_price"] = frappe._("from") + " " + item["formatted_price"]
