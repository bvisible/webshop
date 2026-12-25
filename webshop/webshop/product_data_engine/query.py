# Copyright (c) 2021, Frappe Technologies Pvt. Ltd. and Contributors
# License: GNU General Public License v3. See license.txt

import frappe
# //// Neoffice — cint import: needed by the enable_gift_cards catalogue filter below
# //// (5100ecbe6d: the "gift cards" box finally takes the gift card out of the shop window).
from frappe.utils import cint, flt

from webshop.webshop.doctype.item_review.item_review import get_customer
# //// Neoffice — the product info's body without its stock, for the cards (#691 lot 5)
from webshop.webshop.shopping_cart.product_info import product_info_for_website
from webshop.webshop.utils.product import get_non_stock_item_status
# //// Neoffice — added imports: the loyalty message shown on a product card, and the
# //// currency formatter that honours the shop's "hide currency symbol" setting
# //// (6fea19b1fe, 2025-06-17; 0134ef756e, 2025-07-03).
from webshop.webshop.utils import spellings  # //// Neoffice — added file, see its docstring
from webshop.webshop.utils.loyalty_points import format_loyalty_points_message
from webshop.webshop.utils.site_day import site_day  # //// Neoffice — added file, see its docstring
from webshop.webshop.shopping_cart.cart import get_party
# //// Neoffice — the guest gate at the end of query() (neoffice-maintenance#273).
from webshop.webshop.doctype.webshop_settings.webshop_settings import get_shopping_cart_settings

# //// Neoffice — every price-bearing field a listing row can carry, across the pricing
# //// paths of this file: what a visitor must not see on a site that hides its prices.
# //// Neoffice — multilingual lot 1 (neoffice-maintenance#2029): the searched fields that have translations to look in
TRANSLATED_SEARCH_FIELDS = ("web_item_name", "short_description")

GUEST_HIDDEN_PRICE_FIELDS = (
	"price_list_rate", "formatted_price", "formatted_mrp", "mrp", "current_price",
	"discount_percent", "discount", "formatted_discount_percent", "formatted_discount_rate",
	"price_info", "template_price", "loyalty_points_html", "currency",
)


# //// Neoffice — added. The discount percentage as the item queries compute it,
# //// spelled once so a count query that cannot reference the `discount_percent`
# //// alias can still apply the very same rule as the query it counts.
DISCOUNT_PERCENT_EXPR = (
	"GREATEST("
	"COALESCE(pr.discount_percentage, 0), "
	"CASE WHEN ip_mrp.price_list_rate > 0 AND ip.price_list_rate > 0 "
	"THEN ((ip_mrp.price_list_rate - ip.price_list_rate) / ip_mrp.price_list_rate * 100) "
	"ELSE 0 END)"
)


class ProductQuery:
	"""Query engine for product listing

	Attributes:
	        fields (list): Fields to fetch in query
	        conditions (string): Conditions for query building
	        or_conditions (string): Search conditions
	        page_length (Int): Length of page for the query
	        settings (Document): Webshop Settings DocType
	"""

	def __init__(self):
		self.settings = frappe.get_doc("Webshop Settings")
		# //// Neoffice multi-site: the resolved profile's price list drives price
		# //// display and discount CTEs on this site (fresh doc — safe to shadow).
		# //// (through effective_price_list: a visitor of a professional-only site gets the
		# //// public list, the signed-in reseller the profile's tariff — 2026-09-09)
		from webshop.webshop.multi_site import effective_price_list

		self.settings.price_list = effective_price_list(self.settings.price_list)
		self.page_length = self.settings.products_per_page or 20

		# //// Neoffice — OR GROUPS, ANDed together (where_conditions below): the category's legs
		# //// and the ticked tags are two groups. They shared upstream's one `or_filters` list with
		# //// a one-word search, so a search inside a category returned the union of both.
		self.or_groups = []
		self.filters = [["published", "=", 1]]
		# //// Neoffice — second-hand (2026-09-14): a used unit with nothing left is `sold` and
		# //// leaves every listing; the Stock Ledger Entry hook keeps the flag (utils/used_items.py)
		self.filters.append(["sold", "=", 0])
		# //// Neoffice multi-site: hide items restricted to other sites
		# //// (empty child table = visible everywhere -> empty list = no-op).
		from webshop.webshop.multi_site import excluded_item_names

		excluded = excluded_item_names()
		if excluded:
			self.filters.append(["name", "not in", excluded])
		# //// Neoffice — a gift card leaves the catalogue when the shop does not sell one.
		# //// `enable_gift_cards` already gated the portal entry, the web form and the
		# //// template, but never the listing: the card stayed published and came up in
		# //// /all-products, in search and in an item group, first in the grid on a B2B
		# //// site that never wanted one (a reseller site, reported 2026-09-09).
		# //// Filtering here rather than unpublishing means the merchant keeps the item,
		# //// its price and its history, and one switch puts it back on the shelf.
		# //// `is_gift_card` is a Check, so the column is NOT NULL DEFAULT 0 and `= 0`
		# //// leaves nothing behind.
		if not cint(self.settings.get("enable_gift_cards")):
			self.filters.append(["is_gift_card", "=", 0])
		self.fields = [
			"web_item_name",
			"name",
			"item_name",
			"item_code",
			"website_image",
			# //// Neoffice — image_focus travels with the listing rows: the card computes its
			# //// cover-fit object-position from it (31feefcae6, 2026-04-19).
			"image_focus",
			"variant_of",
			"has_variants",
			"item_group",
			"web_long_description",
			"short_description",
			"route",
			"website_warehouse",
			"ranking",
			"on_backorder",
			"is_gift_card",
			# //// Neoffice — second-hand: the cards badge used and refurbished
			# //// units, and the product page block needs the grade.
			"item_condition",
			# //// Neoffice — the tile badges a product that has a video (utils/videos.py, 2026-09-13).
			"has_video",
			# //// Neoffice — the tile prints the brand and turns the picture on hover
			"brand",
			"slideshow",
			"condition_grade",
		]
		# //// Neoffice — added state: the cached total (the listing shows "N of M"), the
		# //// search term kept for the match-priority ordering, and the sort order
		# //// (2591df1013, 2025-12-14; bfbe33fc4d, 2025-12-15).
		self._total_count_cache = None
		# //// Neoffice — whether the visitor ticked "in stock": an attribute tick on a model then asks for a variant that
		# //// can be bought (query_items_with_attributes, neoffice-maintenance#3337)
		self.in_stock_asked = False
		# //// Neoffice — the search, kept as words and fields and rendered by where_conditions
		# //// with each query's own table alias (a bare `item_code` is ambiguous next to Item Price)
		self._search_words = []
		self._search_fields = []
		# //// Neoffice — by word, the products that write it another way (« roesti » for « Rösti »): utils/spellings.py
		self._written_otherwise = {}
		# Store search term for match priority ordering
		self._search_term = None

	# //// Neoffice — the signature takes a price condition and a sort order; upstream's
	# //// listing has neither a price filter nor sorting (6fea19b1fe, 2025-06-17;
	# //// 3c1e847e26, 2025-06-24).
	def query(self, attributes=None, fields=None, search_term=None, start=0, item_group=None, price_condition=None, sort_order=None):
		"""
		Args:
		        attributes (dict, optional): Item Attribute filters
		        fields (dict, optional): Field level filters
		        search_term (str, optional): Search term to lookup
		        start (int, optional): Page start
		        sort_order (str, optional): Sort order (relevance, price_low_to_high, price_high_to_low, new_arrivals, rating)

		Returns:
		        dict: Dict containing items, item count & discount range
		"""
		# Track if discounts included in field filters
		self.filter_with_discount = bool(fields.get("discount"))
		# //// Neoffice — keep the VALUE of the filter, not just its presence.
		# //// ProductFiltersBuilder.get_discount_filters() offers graded thresholds
		# //// ("10% and below", "20% and below"…) and upstream honoured them in
		# //// filter_results_by_discount(). Our SQL rewrite kept only the boolean, so
		# //// every threshold returned the same thing — all discounted items — and the
		# //// label on screen lied. See _discount_threshold_sql().
		self.discount_threshold = (
			flt(fields.get("discount")[0]) if fields and fields.get("discount") else None
		)
		result, discount_list, website_item_groups, cart_items, count = [], [], [], [], 0

		if fields:
			self.build_fields_filters(fields)
		if item_group:
			self.build_item_group_filters(item_group)
		if search_term:
			self.build_search_filters(search_term)
		if self.settings.hide_variants:
			self.filters.append(["variant_of", "is", "not set"])
		# //// Neoffice — the price range restricts the item set before the facets are counted,
		# //// otherwise the facets described a different catalogue from the one shown.
		if price_condition:
			self.build_price_filters(price_condition)
		# Add stock filter if requested
		if fields and fields.get("in_stock"):
			self.in_stock_asked = True  # //// Neoffice — read by query_items_with_attributes (neoffice-maintenance#3337)
			self.build_stock_filters(True)

		# //// Neoffice — the sort order is kept on the instance: it is applied in the query
		# //// methods below, after the filters.
		# Store sort order for use in query
		self.sort_order = sort_order
		
		
		# query results with proper sorting
		if attributes:
			result, count = self.query_items_with_attributes(attributes, start)
		else:
			result, count = self.query_items(start=start)
# //// Neoffice — upstream discards the search term once the filters are built; it is
# //// kept for the match-priority CASE (bfbe33fc4d, 2025-12-15).

		if self.settings.enabled:
			cart_items = self.get_cart_items()

		# //// Neoffice — a variant listed without a picture shows its template's
		# //// (utils/variant_image.py), before the display details derive from the picture
		from webshop.webshop.utils.variant_image import inherit_template_images

		inherit_template_images(result)
		result, discount_list = self.add_display_details(result, discount_list, cart_items)
		# //// Neoffice — one gate for every pricing path (neoffice-maintenance#273). The
		# //// SQL variants above (price sort, discount filter, custom search) format the
		# //// rate they joined without asking product_info, so a visitor on a site that
		# //// hides its prices still got two priced tiles out of twelve. Stripped here,
		# //// after all of them, so the tile, the search and the carousels agree.
		if frappe.session.user == "Guest" and get_shopping_cart_settings().hide_price_for_guest:
			for item in result:
				for field in GUEST_HIDDEN_PRICE_FIELDS:
					item.pop(field, None)
			discount_list = []

		discounts = []
		if discount_list:
			discounts = [min(discount_list), max(discount_list)]

		# //// Neoffice — the discount filter is applied inside the query methods rather than
		# //// as a post-filter: filtering afterwards broke the paging (the page came back
		# //// short) (8ba1a7ab46, 2025-06-08).
		# Note: Discount filtering is now handled directly in the query methods
		# for better performance (query_items_with_discount_filter and 
		# query_items_with_discount_and_price_sort)

		# //// Neoffice — the payload carries the totals the listing needs (items_count vs
		# //// total_count) so the pager and the "N of M" counter agree (2591df1013,
		# //// 2025-12-14).
		return {
			"items": result, 
			"items_count": len(result),
			"total_count": count,  # This is the count before discount filter
			"discounts": discounts
		}

	def query_items(self, start=0):
		"""Build a query to fetch Website Items based on field filters."""
		# Get total count using get_all with limit 0 for better performance
		# Cache the count for the same filters to avoid repeated queries
		# //// Neoffice — the key covers everything the WHERE reads (where_conditions below)
		cache_key = frappe.utils.cstr(
			[self.filters, self.or_groups, self._search_words, self._search_fields]
		)

		if self._total_count_cache and self._total_count_cache.get('key') == cache_key:
			count = self._total_count_cache.get('count')
		else:
			# //// Neoffice — the one rendering of the listing's conditions (where_conditions);
			# //// this count wrote its own, and the other paths theirs.
			where_clause, values = self.base_where_clause()

			# Execute count query
			count_sql = f"SELECT COUNT(*) FROM `tabWebsite Item` wi{where_clause}"  # //// Neoffice — aliased
			count = frappe.db.sql(count_sql, values)[0][0]
			self._total_count_cache = {'key': cache_key, 'count': count}
			

		# Check if we need special handling for discount filter
		if self.filter_with_discount:
			# Check if we also need price sorting
			if hasattr(self, 'sort_order') and self.sort_order in ["price_low_to_high", "price_high_to_low"]:
				# For discount + price sort, the price sort method will handle it
				pass  # Continue with normal flow
			else:
				# Use optimized query for discount filter only
				return self.query_items_with_discount_filter(start)
		
		# Determine order_by based on sort_order
		if hasattr(self, 'sort_order') and self.sort_order:
			if self.sort_order == "new_arrivals":
				order_by = "creation desc"
			elif self.sort_order == "rating":
				# TODO: Add average_rating field to Website Item
				order_by = "ranking desc"  # Fallback to ranking for now
			elif self.sort_order in ["price_low_to_high", "price_high_to_low"]:
				# For price sorting, we need a custom query
				return self.query_items_with_price_sort(start, self.sort_order)
			else:
				order_by = "ranking desc"
		else:
			order_by = "ranking desc"
		
		# Standard pagination
		page_length = self.page_length
		effective_start = start

		# //// Neoffice — one SQL for every listing without a price sort or a discount tick, search
		# //// or not (it only adds the match priority): the ORM call it replaces could read one
		# //// OR group, and a category page with a ticked tag has two.
		items = self._query_items_with_custom_search(page_length, effective_start, order_by)

		return items, count

	def _query_items_with_custom_search(self, page_length, start, order_by):
		"""Execute query with custom SQL search condition for multi-word search.

		Args:
			page_length (int): Number of items per page
			start (int): Offset for pagination
			order_by (str): ORDER BY clause

		Returns:
			list: List of Website Item dicts
		"""
		# Build field list
		field_list = ", ".join([f"`{field}`" for field in self.fields])

		# //// Neoffice — the conditions come from where_conditions below
		values = []

		# Add match priority values first (they come before WHERE clause values)
		priority_sql, priority_values = self._get_match_priority_sql()
		if priority_sql:
			values.extend(priority_values)

		# //// Neoffice — the WHERE is where_conditions' (no alias: one table). It rendered the
		# //// filters and then EITHER the search OR the one-word search's legs, and dropped
		# //// whatever else sat in the OR list: a category's legs, the tags.
		conditions, where_values = self.where_conditions(prefix="")
		values.extend(where_values)

		# Build WHERE clause
		where_clause = " AND ".join(conditions) if conditions else "1=1"

		# Build ORDER BY with match priority if search is active
		if priority_sql:
			final_order_by = f"match_priority ASC, {order_by}"
			query = f"""
				SELECT {field_list}, {priority_sql} as match_priority
				FROM `tabWebsite Item`
				WHERE {where_clause}
				ORDER BY {final_order_by}
				LIMIT %s OFFSET %s
			"""
		else:
			query = f"""
				SELECT {field_list}
				FROM `tabWebsite Item`
				WHERE {where_clause}
				ORDER BY {order_by}
				LIMIT %s OFFSET %s
			"""
		values.extend([page_length, start])

		results = frappe.db.sql(query, values, as_dict=True)

		# Remove match_priority from results (internal use only)
		for r in results:
			r.pop("match_priority", None)

		return results
	
	# //// Neoffice — added. Upstream applies `discount_percent <= filter` in python
	# //// (filter_results_by_discount); our discount queries run in SQL, so the same
	# //// rule has to be expressed there or the graded filters are inert.
	# //// The value is a float built by flt(), never caller text: interpolating it
	# //// carries no injection risk, and the two parameter styles used across these
	# //// queries (positional and named) make a placeholder impractical.
	def _discount_threshold_sql(self, expression="discount_percent"):
		"""SQL fragment restricting a discount query to the selected threshold."""
		threshold = getattr(self, "discount_threshold", None)
		if not threshold:
			return ""
		return f" AND {expression} <= {flt(threshold)}"

	def _discounted_count_sql(self, where_clause):
		"""COUNT of the items a discount filter would return under `where_clause` (the same
		joins as the listing: the site's price list, a dearer other list, the pricing rules).
		Placeholders: price_list twice, then the where clause's values."""
		return f"""
		SELECT COUNT(*)
		FROM (
			SELECT wi.name
			FROM `tabWebsite Item` wi
			LEFT JOIN `tabItem Price` ip ON wi.item_code = ip.item_code
				AND ip.selling = 1
				AND ip.price_list = %s
			LEFT JOIN `tabItem Price` ip_mrp ON wi.item_code = ip_mrp.item_code
				AND ip_mrp.selling = 1
				AND ip_mrp.price_list != %s
				AND ip_mrp.price_list_rate > COALESCE(ip.price_list_rate, 0)
			LEFT JOIN (
				SELECT
					pri.item_code,
					MAX(pr.discount_percentage) as discount_percentage
				FROM `tabPricing Rule` pr
				INNER JOIN `tabPricing Rule Item Code` pri ON pri.parent = pr.name
				WHERE pr.disable = 0
				AND pr.selling = 1
				AND pr.discount_percentage > 0
				-- //// Neoffice — the day of the site, not the server's (utils/site_day.py)
				AND (pr.valid_from IS NULL OR pr.valid_from <= {site_day()})
				AND (pr.valid_upto IS NULL OR pr.valid_upto >= {site_day()})
				GROUP BY pri.item_code
			) pr ON wi.item_code = pr.item_code
			{where_clause}
			-- //// Neoffice — discount threshold applied in SQL (c3ba31203f): the filter label promised N percent and less, the query returned every discount
			AND (pr.discount_percentage > 0 OR (ip_mrp.price_list_rate > 0 AND ip.price_list_rate > 0))
			{self._discount_threshold_sql(DISCOUNT_PERCENT_EXPR)}
		) as discounted_count
		"""

	def base_where_clause(self, prefix="wi."):
		"""The listing's conditions (where_conditions) as a WHERE clause and its values."""
		conditions, values = self.where_conditions(prefix)
		return (" WHERE " + " AND ".join(conditions)) if conditions else "", values

	# //// Neoffice — added (2026-09-24, neoffice-maintenance#737): the listing's WHERE, rendered in ONE place. Each SQL path
	# //// (the count, the page, the price sort, the discount, the sidebar's discount count)
	# //// rendered its own share of the filters, and none rendered all of them. Measured on
	# //// osiris: sorted by price, a category of 12 products listed the whole catalogue (305),
	# //// and a two-word search too; ticked "discounted", a category or a search listed every
	# //// discounted product of the shop; a Table MultiSelect facet was dropped by every path but
	# //// the ORM one, "not set" read NULL where the ORM reads NULL or "", and an empty IN list
	# //// wrote `IN ()`. Every path now reads this, with its own table alias.
	def where_conditions(self, prefix="wi."):
		"""(conditions to join with AND, their positional values in order): every filter, each
		OR group as one parenthesised alternative (the category, the ticked tags), and every word
		of the search, found in any of the searched fields."""
		conditions, values = [], []
		# //// the AND filters, then each OR group, then every word of the search
		for condition in self.filters:
			rendered = self._condition_sql(condition, prefix)
			if rendered:
				conditions.append(rendered[0])
				values.extend(rendered[1])
		for group in self.or_groups:
			alternatives = [rendered for rendered in (self._condition_sql(c, prefix) for c in group) if rendered]
			if alternatives:
				conditions.append("(" + " OR ".join(sql for sql, _ in alternatives) + ")")
				for _, alternative_values in alternatives:
					values.extend(alternative_values)
		for word in self._search_words:
			if not self._search_fields:
				conditions.append("1=0")
				continue
			# //// the word, in any of the searched fields
			alternatives = [f"LOWER({prefix}`{field}`) LIKE %s" for field in self._search_fields]
			alternative_values = [f"%{word}%"] * len(self._search_fields)
			# //// Neoffice — multilingual lot 1 (neoffice-maintenance#2029): the word is also looked for in the
			# //// translations the visitor can read, in the language of the page. Nothing is added without one.
			from webshop.webshop.utils.localized import search_condition

			# //// the listing's own SQL has no alias (prefix is empty): an unqualified `name` inside the sub-query
			# //// would read the translation's own name, so the table is named in that case
			name_sql = f"{prefix}`name`" if prefix else "`tabWebsite Item`.`name`"
			translated = search_condition(
				"Website Item", name_sql, [f for f in self._search_fields if f in TRANSLATED_SEARCH_FIELDS], word
			)
			# //// Neoffice — see above: the translations' clause is one more alternative of the word
			if translated:
				alternatives.append(translated[0])
				alternative_values.extend(translated[1])
			# //// Neoffice — and so are the products that write the word another way
			named = self._written_otherwise.get(word)
			if named:
				alternatives.append(f"{name_sql} IN ({', '.join(['%s'] * len(named))})")
				alternative_values.extend(named)
			conditions.append("(" + " OR ".join(alternatives) + ")")
			values.extend(alternative_values)
		return conditions, values

	@staticmethod
	def _condition_sql(condition, prefix):
		"""(sql, values) for one engine filter, or None when it filters nothing. A filter is
		[field, operator, value], or [child doctype, field, operator, value] for a Table
		MultiSelect facet (build_fields_filters). Only a real column is ever rendered: a key
		that is not one is ignored, as the ORM refused it."""
		if not isinstance(condition, (list, tuple)) or len(condition) < 3:
			return None
		child = None
		if len(condition) >= 4:
			child, field, operator, value = condition[:4]
		else:
			field, operator, value = condition[:3]
		if not _is_column(child or "Website Item", field):
			return None
		operator = str(operator).lower()
		column = f"`{field}`" if child else f"{prefix}`{field}`"
		if operator in ("in", "not in"):
			value = list(value) if isinstance(value, (list, tuple, set)) else [value]
			if not value:
				# nothing is IN an empty list; everything is NOT IN it (the ORM's reading)
				return ("1=0", []) if operator == "in" else None
			sql = f"{column} {operator.upper()} ({', '.join(['%s'] * len(value))})"
		elif operator in ("=", "!=", "like", "not like", ">", "<", ">=", "<="):
			sql, value = f"{column} {operator.upper()} %s", [value]
		elif operator == "is":
			# the ORM's reading of "set" / "not set": NULL and the empty string are both unset
			sql = f"IFNULL({column}, '') {'!=' if value == 'set' else '='} ''"
			value = []
		else:
			return None
		if child:
			return f"{prefix}`name` IN (SELECT parent FROM `tab{child}` WHERE {sql})", value
		return sql, value

	def query_items_with_discount_filter(self, start=0):
		"""Query items that have active discounts using optimized SQL."""
		# Use the new optimized method with caching
		return self.query_items_with_discount_optimized(start)
	
	def query_items_with_discount_and_price_sort(self, start, sort_order, price_list, where_clause, values):
		"""Optimized query for items with discounts, sorted by price"""
		# Build field list
		field_list = ", ".join([f"wi.`{field}`" for field in self.fields])
		
		# Determine sort direction and aggregate function
		is_price_sort = sort_order in ["price_low_to_high", "price_high_to_low"]
		sort_direction = "ASC" if sort_order == "price_low_to_high" else "DESC"
		aggregate_func = "MIN" if sort_order == "price_low_to_high" else "MAX"
		default_price = "999999999" if sort_order == "price_low_to_high" else "0"
		
		# Determine ORDER BY clause
		if is_price_sort:
			order_by = f"current_price {sort_direction}, ranking DESC"
		elif sort_order == "new_arrivals":
			order_by = "creation DESC, ranking DESC"
		elif sort_order == "rating":
			order_by = "ranking DESC"
		elif sort_order == "relevance":
			order_by = "ranking DESC"
		else:
			order_by = "ranking DESC"
		
		# Build optimized query that combines discount detection and price sorting
		# //// Neoffice — applies the selected discount threshold here too (c3ba312 "fix(shop): item group pages lost their own items, their secondary categories and the discount threshold"); see _discount_threshold_sql().
		query_sql = f"""
		WITH discounted_items AS (
			SELECT 
				{field_list},
				wi.creation,
				COALESCE(
					CASE 
						WHEN wi.has_variants = 1 THEN
							(SELECT {aggregate_func}(vip.price_list_rate)
							 FROM `tabItem Price` vip
							 INNER JOIN `tabItem` vi ON vi.name = vip.item_code
							 WHERE vi.variant_of = wi.item_code
							 AND vip.selling = 1
							 AND vip.price_list = %s
							 AND vip.price_list_rate > 0)
						ELSE ip.price_list_rate
					END,
					{default_price}
				) as current_price,
				GREATEST(
					-- Pricing rule discount
					COALESCE(pr.discount_percentage, 0),
					-- Price list comparison discount
					CASE 
						WHEN ip_mrp.price_list_rate > 0 AND ip.price_list_rate > 0 
						THEN ((ip_mrp.price_list_rate - ip.price_list_rate) / ip_mrp.price_list_rate * 100)
						ELSE 0
					END
				) as discount_percent,
				ip.price_list_rate,
				ip_mrp.price_list_rate as mrp
			FROM `tabWebsite Item` wi
			LEFT JOIN `tabItem Price` ip ON wi.item_code = ip.item_code 
				AND ip.selling = 1 
				AND ip.price_list = %s
			LEFT JOIN `tabItem Price` ip_mrp ON wi.item_code = ip_mrp.item_code 
				AND ip_mrp.selling = 1 
				AND ip_mrp.price_list != %s
				AND ip_mrp.price_list_rate > COALESCE(ip.price_list_rate, 0)
			LEFT JOIN (
				-- Get best discount from pricing rules
				SELECT 
					pri.item_code,
					MAX(pr.discount_percentage) as discount_percentage
				FROM `tabPricing Rule` pr
				INNER JOIN `tabPricing Rule Item Code` pri ON pri.parent = pr.name
				WHERE pr.disable = 0
				AND pr.selling = 1
				AND pr.discount_percentage > 0
				-- //// Neoffice — the day of the site, not the server's (utils/site_day.py)
				AND (pr.valid_from IS NULL OR pr.valid_from <= {site_day()})
				AND (pr.valid_upto IS NULL OR pr.valid_upto >= {site_day()})
				GROUP BY pri.item_code
			) pr ON wi.item_code = pr.item_code
			{where_clause}
		)
		SELECT *
		FROM discounted_items
		-- //// Neoffice — discount threshold applied in SQL (c3ba31203f): the filter label promised N percent and less, the query returned every discount
		WHERE discount_percent > 0{self._discount_threshold_sql()}
		ORDER BY {order_by}
		LIMIT %s OFFSET %s
		"""
		
		# Build values list
		query_values = [price_list, price_list, price_list]  # For the price lookups
		query_values.extend(values)  # For WHERE conditions
		query_values.extend([self.page_length, start])  # For LIMIT and OFFSET
		
		items = frappe.db.sql(query_sql, query_values, as_dict=True)
		
		# Get count of discounted items
		# //// Neoffice — same discount threshold applied to the count query, see _discount_threshold_sql() (c3ba312 "fix(shop): item group pages lost their own items, their secondary categories and the discount threshold").
		# //// Neoffice — the SQL moved to _discounted_count_sql() so the sidebar can count the
		# //// same way (count_discounted_items, 2026-09-14)
		count_sql = self._discounted_count_sql(where_clause)
		count_values = [price_list, price_list]
		count_values.extend(values)
		count = frappe.db.sql(count_sql, count_values)[0][0]

		# Add additional item details
		discount_list = []
		cart_items = self.get_cart_items() if self.settings.enabled else []
				
		for item in items:
			# Format price info
			if item.get("price_list_rate"):
				from webshop.webshop.utils.utils import format_currency_value
				currency = frappe.db.get_single_value("Webshop Settings", "company") 
				if currency:
					currency = frappe.db.get_value("Company", currency, "default_currency") or "USD"
				else:
					currency = "USD"
				
				item["currency"] = currency
				item["formatted_price"] = format_currency_value(item.price_list_rate, currency=currency)
				prefix_from_when_several_offers(item)
				mark_if_bookable(item)
				if item.get("mrp") and item.mrp > item.price_list_rate:
					item["formatted_mrp"] = format_currency_value(item.mrp, currency=currency)
				
				if item.get("discount_percent"):
					item["discount_percent"] = flt(item.discount_percent)
					discount_list.append(item.discount_percent)
					item["discount"] = f"{int(item.discount_percent)}% OFF"
			
			# Add stock info
			if self.settings.show_stock_availability:
				self.get_stock_availability(item)
			
			# Check cart and wishlist status
			item.in_cart = item.item_code in cart_items
			item.wished = frappe.db.exists("Wishlist Item", {"item_code": item.item_code, "parent": frappe.session.user})
			
			# Add loyalty points information if enabled
			if self.settings.enable_loyalty_points and (frappe.session.user != "Guest" or self.settings.show_loyalty_points_for_guests):
				if item.get("formatted_price") and item.get("current_price"):
					customer = frappe.session.user if frappe.session.user != "Guest" else None
					loyalty_info = format_loyalty_points_message(item.item_code, item.current_price, 1, customer)
					if loyalty_info and loyalty_info.get("earned_text"):
						item.loyalty_points_html = loyalty_info["earned_text"]
			
			# Clean up temporary fields
			for field in ["current_price", "price_list_rate", "mrp"]:
				if field in item:
					del item[field]
		
		return items, count
	
	def query_items_with_regular_discount_flow(self, start):
		"""Fallback method using regular flow with buffer for discount filtering."""
		# Temporarily disable filter_with_discount to avoid recursion
		self.filter_with_discount = False
		
		# Fetch more items with buffer
		old_page_length = self.page_length
		self.page_length = old_page_length * 20  # 20x buffer
		
		# Get items using regular query
		items, count = self.query_items(start)
		
		# Restore page length
		self.page_length = old_page_length
		self.filter_with_discount = True
		
		return items, count
	
	def query_items_with_price_sort(self, start, sort_order):
		"""Query items with price-based sorting using SQL join"""
		# Get default price list from settings
		# //// Neoffice multi-site — le tarif du site prime.
		from webshop.webshop.multi_site import effective_price_list

		price_list = effective_price_list()

		# //// Neoffice — the WHERE is where_conditions' (see there): this one dropped the
		# //// category's legs and every search of more than one word, so a category sorted by
		# //// price listed the whole catalogue.
		where_clause, values = self.base_where_clause("wi.")
		
		# If discount filter is active, use optimized query
		if self.filter_with_discount and price_list:
			return self.query_items_with_discount_and_price_sort(start, sort_order, price_list, where_clause, values)
		
		# Count query - create a copy of values for count query
		count_values = values.copy()
		count_sql = f"""
			SELECT COUNT(DISTINCT wi.name) 
			FROM `tabWebsite Item` wi
			{where_clause}
		"""
		count = frappe.db.sql(count_sql, count_values)[0][0]
		
		# Main query with price join
		order_clause = "ASC" if sort_order == "price_low_to_high" else "DESC"
		
		# Build field list
		field_list = ", ".join([f"wi.`{field}`" for field in self.fields])
		
		# For templates with variants, we need to get the min or max price of their variants
		# For "low to high", use MIN price and 999999999 as default for items without price (they appear last)
		# For "high to low", use MAX price and 0 as default (they appear first)
		default_price = "999999999" if sort_order == "price_low_to_high" else "0"
		aggregate_func = "MIN" if sort_order == "price_low_to_high" else "MAX"
		
		# Build the query SQL with proper parameter placeholders
		if price_list:
			query_sql = f"""
				SELECT DISTINCT {field_list}, 
					CASE 
						WHEN wi.has_variants = 1 THEN
							COALESCE(
								(SELECT {aggregate_func}(vip.price_list_rate)
								 FROM `tabItem Price` vip
								 INNER JOIN `tabItem` vi ON vi.name = vip.item_code
								 WHERE vi.variant_of = wi.item_code
								 AND vip.selling = 1
								 AND vip.price_list = %s
								 AND vip.price_list_rate > 0),
								{default_price}
							)
						ELSE 
							COALESCE(ip.price_list_rate, {default_price})
					END as sort_price
				FROM `tabWebsite Item` wi
				LEFT JOIN `tabItem Price` ip ON wi.item_code = ip.item_code 
					AND ip.selling = 1 
					AND ip.price_list = %s
				{where_clause}
				ORDER BY sort_price {order_clause}, wi.ranking DESC
				LIMIT %s OFFSET %s
			"""
			
			# Build values list for the query in the correct order
			# The price_list parameters come BEFORE the WHERE clause in the SQL
			query_values = [price_list, price_list]  # First the price lists (subquery, then join)
			query_values.extend(values)  # Then the WHERE clause values
		else:
			# No price list configured - sort by default price
			query_sql = f"""
				SELECT DISTINCT {field_list}, 
					{default_price} as sort_price
				FROM `tabWebsite Item` wi
				{where_clause}
				ORDER BY sort_price {order_clause}, wi.ranking DESC
				LIMIT %s OFFSET %s
			"""
			query_values = values.copy()
		
		# Add limit and offset
		query_values.extend([self.page_length, start])
		
		items = frappe.db.sql(query_sql, query_values, as_dict=True)
		
		# Remove the sort_price field from results
		for item in items:
			if 'sort_price' in item:
				del item['sort_price']
		
		return items, count

	def query_items_with_attributes(self, attributes, start=0):
		"""Build a query to fetch Website Items based on field & attribute filters."""
		item_codes = []

		for attribute, values in attributes.items():
			if not isinstance(values, list):
				values = [values]

			# get items that have selected attribute & value
			item_code_list = frappe.db.get_all(
				"Item",
				fields=["item_code"],
				filters=[
					["published_in_website", "=", 1],
					["Item Variant Attribute", "attribute", "=", attribute],
					["Item Variant Attribute", "attribute_value", "in", values],
				],
			)
			item_codes.append({x.item_code for x in item_code_list})

		if item_codes:
			item_codes = set.intersection(*item_codes)
			# //// Neoffice — a shop that lists MODELS (neoffice-maintenance#3337): the lookup above reads the items that
			# //// carry the card, whose own rows hold no size and no colour; those sit on the variants, which have no
			# //// card. The models that have a live variant carrying every ticked value are found too, and listed
			# //// (product_data_engine/model_attributes.py). Where the shop shows only what is in stock, or the visitor
			# //// ticked "in stock", that variant must be one that can be bought. A shop that hides its variants is
			# //// left as it was: Webshop Settings refuses attribute facets there (b103d68868).
			from webshop.webshop.product_data_engine.model_attributes import (
				lists_models,
				models_matching_attributes,
				shows_only_what_is_in_stock,
			)

			if lists_models(self.settings):
				only_in_stock = self.in_stock_asked or shows_only_what_is_in_stock(self.settings)
				item_codes |= models_matching_attributes(attributes, only_in_stock)
			item_codes = list(item_codes)
			self.filters.append(["item_code", "in", item_codes])

		items, count = self.query_items(start=start)

		return items, count

	def build_fields_filters(self, filters):
		"""Build filters for field values

		Args:
		        filters (dict): Filters
		"""
		for field, values in filters.items():
			# //// Neoffice — a facet with no value is dropped instead of being rendered empty.
			if not values:
				continue
				
			# Handle discount filter separately - it's processed in query methods
			if field == "discount":
				# Skip here as it's handled by query_items_with_discount_filter
				continue
				
			# Handle stock filter
			if field == "in_stock" and values:
				# Will be handled separately in add_stock_filter
				continue

			# //// Neoffice — the "second-hand only" toggle of the sidebar (2026-09-13): one
			# //// key, resolved here to the conditions of utils/used_items.py, so the toggle,
			# //// the chips and the /occasions page all mean the same thing.
			if field == "second_hand":
				from webshop.webshop.utils.used_items import SECOND_HAND_CONDITIONS

				self.filters.append(["item_condition", "in", list(SECOND_HAND_CONDITIONS)])
				continue

			# Get tags
			if field == "_user_tags":
				if isinstance(values, list):
					# Create OR filters for each tag
					tag_filters = []
					for tag in values:
						# Tags can be stored with or without leading comma
						tag_filters.append(["_user_tags", "like", f"%{tag}%"])

					# //// Neoffice — the tags are their own OR group (see or_groups in __init__)
					self.or_groups.append(tag_filters)
				continue

			# Special handling for item_group field
			if field == "item_group":
				# Use the specialized item_group filter builder
				# Handle both single value and list of values
				if isinstance(values, list) and len(values) > 1:
					# For multiple item groups, we need to collect all possible groups
					# and use IN clause for OR logic
					all_groups = []
					for item_group in values:
						# Get child groups for each selected group
						from webshop.webshop.doctype.override_doctype.item_group import get_child_groups_for_website
						try:
							include_groups = get_child_groups_for_website(item_group, include_self=True)
							if include_groups:
								include_groups = [x.name for x in include_groups]
								all_groups.extend(include_groups)
							else:
								# If no child groups found, at least include the group itself
								all_groups.append(item_group)
						except Exception as e:
							frappe.log_error(f"Error getting child groups for {item_group}: {str(e)}")
							# On error, at least include the group itself
							all_groups.append(item_group)
					
					# Remove duplicates and add as single IN filter
					all_groups = list(set(all_groups))

					if all_groups:
						self.filters.append(["item_group", "in", all_groups])
					else:
						# If no groups found at all, add impossible condition
						self.filters.append(["name", "=", "no_match_found"])
				else:
					# Single item group
					single_value = values[0] if isinstance(values, list) else values
					self.build_item_group_filters(single_value)
				continue

			# handle multiselect fields in filter addition
			meta = frappe.get_meta("Website Item", cached=True)
			df = meta.get_field(field)
			# //// Neoffice — Table MultiSelect fields (our tag filters) are read through their
			# //// child table; upstream only knows Link and Select (6fea19b1fe, 2025-06-17).
			if df and df.fieldtype == "Table MultiSelect":
				child_doctype = df.options
				child_meta = frappe.get_meta(child_doctype, cached=True)
				fields = child_meta.get("fields")
				if fields:
					self.filters.append([child_doctype, fields[0].fieldname, "IN", values])
			elif isinstance(values, list):
				# If value is a list use `IN` query
				self.filters.append([field, "in", values])
			else:
				# `=` will be faster than `IN` for most cases
				self.filters.append([field, "=", values])

	def build_item_group_filters(self, item_group):
		"Add filters for Item group page and include Website Item Groups."
		# //// Neoffice — the rule is item_group_or_filters() below, which the sidebar's facets
		# //// read too (filters.py ProductFiltersBuilder.scope): they count what the grid lists.
		# //// Its own OR group (see or_groups in __init__).
		self.or_groups.append(self.item_group_or_filters(item_group))

	# //// Neoffice — moved out of build_item_group_filters (2026-09-24), unchanged, so that the
	# //// facets of a category page descend exactly as its grid does.
	@staticmethod
	def item_group_or_filters(item_group):
		"""The OR filters of a category page: the group and its sub-categories shown on the
		website, or a product published into it as a secondary category."""
		from webshop.webshop.doctype.override_doctype.item_group import get_child_groups_for_website

		# //// Neoffice — an Item Group page ALWAYS lists the items of its
		# //// descendants. Upstream gates that on the group's `include_descendants`
		# //// flag, which is off by default: a parent category then rendered empty
		# //// while every product sat one level below. We descend unconditionally.
		# ////
		# //// The group ITSELF is always part of the set, whatever its
		# //// `show_in_website`: that flag means "offer this group in the menu and
		# //// the filters", never "hide the products of the page being browsed".
		# //// Deriving the list from get_child_groups_for_website(include_self=True)
		# //// — which filters on show_in_website — silently dropped the parent's own
		# //// items as soon as it had one published child.
		# ////
		# //// The lookup stays wrapped: a shop whose root group had been renamed (a
		# //// French install) made it raise and took the whole listing down with it
		# //// (1694f451eb, 2025-12-15). Starting the set at [item_group] means such a
		# //// page still lists its own products instead of nothing.
		include_groups = [item_group]
		try:
			include_groups += [
				group.name
				for group in (get_child_groups_for_website(item_group) or [])
				if group.name != item_group
			]
		except Exception:
			frappe.log_error(
				"Webshop: item group filter",
				f"Could not resolve the child groups of {item_group}:\n{frappe.get_traceback()}",
			)

		# //// Neoffice — restored: these are OR filters, and the Website Item Group
		# //// leg is back. A previous rewrite turned them into a hard AND filter and
		# //// dropped the secondary-category leg as "complex joins", which killed the
		# //// `website_item_groups` table: a product published into a second category
		# //// from the desk never appeared on that category's page.
		# //// It is expressed as a name list rather than upstream's doctype-qualified
		# //// filter (`["Website Item Group", ...]`) because our count query builds raw
		# //// SQL over `tabWebsite Item` alone and cannot join a child table.
		item_group_filters = [["item_group", "in", include_groups]]

		secondary = frappe.get_all(
			"Website Item Group", filters={"item_group": item_group}, pluck="parent"
		)
		if secondary:
			item_group_filters.append(["name", "in", sorted(set(secondary))])

		return item_group_filters  # //// Neoffice — returned, see build_item_group_filters

	def build_search_filters(self, search_term):
		# //// Neoffice — the search is rewritten below. ▼▼▼ Upstream builds one LIKE per field
		# //// on the whole term, so "glock 17" matched nothing when the product is "Glock 17
		# //// Gen5". Words are matched independently and ALL must be found, in any field
		# //// (0ca4b97e72, 2025-12-12), and the results are ordered by where the match
		# //// happened — name, then code, then description (bfbe33fc4d, 2025-12-15). ▲▲▲
		"""Query search term in specified fields with fuzzy multi-word matching.

		Improvements over simple LIKE search:
		- Case-insensitive matching
		- Multi-word search (each word is searched independently)
		- Order-independent (words can appear in any order)
		- Tolerant of extra spaces

		Args:
		        search_term (str): Search candidate
		"""
		# //// Neoffice — an empty search is not a filter (see the block above).
		if not search_term or not search_term.strip():
			return

		search_term = search_term.strip()
		# Store for match priority ordering
		self._search_term = search_term

		# First check if search term matches an exact item_code (case-insensitive)
		exact_match = frappe.db.exists("Website Item", {"item_code": search_term})
		if exact_match:
			# If exact item_code match found, only filter by that
			self.filters.append(["item_code", "=", search_term])
			return

		# //// Neoffice — a reference typed whole finds its product (#691 plan note 20, B4): its
		# //// barcode, its manufacturer's part number, its supplier's reference where the shop
		# //// allows it (product_data_engine/references.py). None of them is in a searched field.
		from webshop.webshop.product_data_engine.references import listing_codes

		referenced = listing_codes(search_term)
		if referenced:
			self.filters.append(["item_code", "in", referenced])
			return

		# Default fields to search from
		# //// Neoffice — item_code and item_group are searched too: a buyer pasting a
		# //// reference found nothing (87cde0532f, 2025-06-24; e5c9f74cf0, 2025-12-15).
		default_fields = {"item_code", "item_name", "description", "web_long_description", "item_group"}

		# Get meta search fields
		meta = frappe.get_meta("Website Item")
		meta_fields = set(meta.get_search_fields())

		# Join the meta fields and default fields set
		search_fields = default_fields.union(meta_fields)
		if frappe.db.count("Website Item", cache=True) > 50000:
			search_fields.discard("web_long_description")

		# //// Neoffice — see the block marker above: multi-word matching, the SQL condition it
		# //// produces, the match-priority CASE and the price filters (which upstream does
		# //// not have at all).
		# Split search term into individual words and normalize
		# This allows "glock 17" to match "Glock 17 Gen5" regardless of order or case
		words = [w.strip().lower() for w in search_term.split() if w.strip()]

		if not words:
			return

		# //// Neoffice — every word must be found, in any of the fields: (field1 LIKE %word1% OR
		# //// field2 LIKE %word1% …) AND (field1 LIKE %word2% OR …). Kept as words and fields and
		# //// rendered by where_conditions, one word or several alike: a one-word search used to
		# //// be legs of the shared OR list, a longer one a ready-made SQL string without a table
		# //// alias, and the price sort and the discount paths rendered neither.
		self._search_words = words
		self._search_fields = sorted(field for field in search_fields if _is_column("Website Item", field))
		self._written_otherwise = {
			word: spellings.written_otherwise("Website Item", word, self._search_fields) for word in words
		}

	def _get_match_priority_sql(self, table_alias=""):
		"""Generate SQL CASE WHEN clause for search match priority.

		Priority order (lower is better):
		1. web_item_name match
		2. item_name match
		3. item_code match
		4. brand match
		5. item_group match
		6. description match
		7. web_long_description match
		8. No match (fallback)

		Args:
			table_alias (str): Table alias prefix (e.g., "wi." or "")

		Returns:
			tuple: (case_sql, values) or (None, []) if no search term
		"""
		if not self._search_term:
			return None, []

		search_pattern = f"%{self._search_term}%"
		prefix = f"{table_alias}." if table_alias else ""
		# //// Neoffice — a name written another way than it is typed is the name all the same
		named = spellings.written_otherwise("Website Item", self._search_term, ("web_item_name", "item_name"))
		otherwise = f" OR {prefix}`name` IN ({', '.join(['%s'] * len(named))})" if named else ""
		# //// Neoffice — `otherwise` ranks with the name as typed
		case_sql = f"""
			CASE
				WHEN {prefix}`web_item_name` LIKE %s{otherwise} THEN 1
				WHEN {prefix}`item_name` LIKE %s THEN 2
				WHEN {prefix}`item_code` LIKE %s THEN 3
				WHEN {prefix}`brand` LIKE %s THEN 4
				WHEN {prefix}`item_group` LIKE %s THEN 5
				WHEN {prefix}`description` LIKE %s THEN 6
				WHEN {prefix}`web_long_description` LIKE %s THEN 7
				ELSE 8
			END
		"""
		values = [search_pattern, *named] + [search_pattern] * 6  # //// Neoffice — `named`, above
		return case_sql, values

	def build_price_filters(self, price_condition):
		"""Build price filters to filter products by price range.
		
		Args:
			price_condition (dict): Dict containing min_price and max_price
		"""
		if not price_condition:
			return
				
		# Get store settings
		settings = frappe.get_cached_doc("Webshop Settings")
		
		# Get default price list
		default_price_list = settings.price_list

		# Instead of using a direct SQL subquery, we will store the item IDs 
		# that match our price criteria and use them as a filter
		min_price = price_condition.get("min_price")
		max_price = price_condition.get("max_price")
		
		# Build conditions for SQL query
		conditions = [
			"price_list = %s",
			"selling = 1"
		]
		
		values = [default_price_list]
		
		if min_price is not None:
			conditions.append("price_list_rate >= %s")
			values.append(float(min_price))
		
		if max_price is not None:
			conditions.append("price_list_rate <= %s")
			values.append(float(max_price))
		
		# Get item codes that match price criteria
		item_codes_query = """
			SELECT item_code 
			FROM `tabItem Price` 
			WHERE {}
		""".format(" AND ".join(conditions))
				
		item_codes = [d[0] for d in frappe.db.sql(item_codes_query, values)]
		
		if item_codes:
			# Add filter to include only items with retrieved codes
			self.filters.append(["item_code", "in", item_codes])
		else:
			# If no articles match, add an impossible condition to return nothing
			self.filters.append(["name", "=", "no_match_found"])
			
	def build_stock_filters(self, in_stock_only=True):
		"""Build filters to show only in-stock items.
		
		Args:
			in_stock_only (bool): If True, filter only in-stock items
		"""
		if not in_stock_only:
			return
			
		# //// Neoffice — a MODEL (an item with variants) is told by its variants (neoffice-maintenance#3343). Upstream read the
		# //// stock of the card's own item for every card; a model's own item never holds stock (a bin belongs to a variant) and
		# //// a shop that lists models lost every one of them the moment the box was ticked, whatever its variants held. The
		# //// condition is the size facet's (model_attributes.VARIANT_IN_STOCK), not a copy of it.
		from webshop.webshop.product_data_engine.model_attributes import MODEL_IN_STOCK, PLAIN_ITEM_HOLDS

		# Get all item codes that are in stock
		# This includes checking actual stock and also non-stock items
		# //// Neoffice — an f-string: the condition of a model is spliced in below
		stock_items_query = f"""
			SELECT DISTINCT wi.item_code
			FROM `tabWebsite Item` wi
			LEFT JOIN `tabItem` i ON wi.item_code = i.item_code
			WHERE wi.published = 1
			-- //// Neoffice — second-hand (2026-09-14): a sold used unit is out of every listing
			AND wi.sold = 0
			AND (
				-- //// Neoffice — a model: one of its live variants can be bought (see above)
				(IFNULL(i.has_variants, 0) = 1 AND {MODEL_IN_STOCK})
				-- Non-stock items are always "in stock"
				OR (IFNULL(i.has_variants, 0) = 0 AND i.is_stock_item = 0)
				-- //// Neoffice — Stock items with actual stock: a plain item reads its own bin, a model its variants (above).
				-- //// Upstream read actual_qty of the card's warehouse alone: a group warehouse held nothing and a fully
				-- //// reserved item stayed listed (neoffice-maintenance#3351).
				OR (IFNULL(i.has_variants, 0) = 0 AND i.is_stock_item = 1 AND {PLAIN_ITEM_HOLDS})
				-- Items on backorder
				OR wi.on_backorder = 1
			)
		"""
		
		in_stock_items = [d[0] for d in frappe.db.sql(stock_items_query)]
		
		if in_stock_items:
			self.filters.append(["item_code", "in", in_stock_items])
		else:
			# No items in stock, return empty result
			self.filters.append(["name", "=", "no_match_found"])
	

	def add_display_details(self, result, discount_list, cart_items):
		"""Add price and availability details in result."""
		for item in result:
			# //// Neoffice — the price only: the card's stock is get_stock_availability's, below,
			# //// and was computed a second time, unread, inside the product info (#691 lot 5)
			product_info = product_info_for_website(
				item.item_code, skip_quotation_creation=True, with_stock=False
			).get("product_info")

			if product_info and product_info["price"]:
				# update/mutate item and discount_list objects
				self.get_price_discount_info(item, product_info["price"], discount_list)

			if self.settings.show_stock_availability:
				self.get_stock_availability(item)

			item.in_cart = item.item_code in cart_items

			item.wished = False
			if frappe.db.exists(
				"Wishlist Item", {"item_code": item.item_code, "parent": frappe.session.user}
			):
				item.wished = True

			# //// Neoffice — the loyalty points a product earns are computed for the card
			# //// (6fea19b1fe, 2025-06-17).
			# Add loyalty points information if enabled
			if self.settings.enable_loyalty_points and (frappe.session.user != "Guest" or self.settings.show_loyalty_points_for_guests):
				if item.get("formatted_price") and item.get("price_list_rate"):
					customer = frappe.session.user if frappe.session.user != "Guest" else None
					loyalty_info = format_loyalty_points_message(item.item_code, item.price_list_rate, 1, customer)
					if loyalty_info and loyalty_info.get("earned_text"):
						item.loyalty_points_html = loyalty_info["earned_text"]

		return result, discount_list

	def get_price_discount_info(self, item, price_object, discount_list):
		"""Modify item object and add price details."""
		# //// Neoffice — prices are formatted with the shop's currency setting (0134ef756e,
		# //// 2025-07-03).
		from webshop.webshop.utils.utils import format_currency_value
		
		fields = ["formatted_mrp", "formatted_price", "price_list_rate"]
		for field in fields:
			item[field] = price_object.get(field)

		# //// Neoffice — see above: formatted_price is overridden after upstream has built it,
		# //// so the setting applies everywhere the listing shows a price.
		# Override formatted_price with our custom formatting
		if price_object.get("price_list_rate") is not None:
			item["formatted_price"] = format_currency_value(
				price_object.get("price_list_rate"),
				currency=price_object.get("currency")
			)
			prefix_from_when_several_offers(item)
			mark_if_bookable(item)
			
		# Also format MRP if it exists
		if price_object.get("mrp_rate") is not None:
			item["formatted_mrp"] = format_currency_value(
				price_object.get("mrp_rate"),
				currency=price_object.get("currency")
			)

		if price_object.get("discount_percent"):
			item.discount_percent = flt(price_object.discount_percent)
			discount_list.append(price_object.discount_percent)

		if item.formatted_mrp:
			item.discount = price_object.get("formatted_discount_percent") or price_object.get(
				"formatted_discount_rate"
			)

	def get_stock_availability(self, item):
		"""Modify item object and add stock details."""
		# //// Neoffice — the stock shown on a card is the webshop stock (projected, minus POS
		# //// reservations, per source when multi-warehouse is on) — see utils/product.py
		# //// (17128042fc / f3d9fb5de7, 2025-12; 5bf2e88a1b, 2026-08-25). The rule itself lives
		# //// in get_web_item_stock_availability since 2026-09-30, where the desk's item lists
		# //// read the same verdict; upstream computes it inline here, through the wishlist's
		# //// get_stock_availability, without the stock quantity.
		from webshop.webshop.utils.product import get_web_item_stock_availability

		availability = get_web_item_stock_availability(item)
		item.in_stock = availability.in_stock
		item.stock_qty = availability.stock_qty

	def get_cart_items(self):
		customer = get_customer(silent=True)
		if customer:
			quotation = frappe.get_all(
				"Quotation",
				fields=["name"],
				filters={
					"party_name": customer,
					"contact_email": frappe.session.user,
					"order_type": "Shopping Cart",
					"docstatus": 0,
				},
				order_by="modified desc",
				limit_page_length=1,
			)
			if quotation:
				items = frappe.get_all(
					"Quotation Item", fields=["item_code"], filters={"parent": quotation[0].get("name")}
				)
				items = [row.item_code for row in items]
				return items

		return []
	
	def get_user_discount_cache_key(self, item_codes=None):
		"""Generate a unique cache key per user and context"""
		key_parts = [
			"discount_filter",
			frappe.session.user,
			self.settings.price_list,
			frappe.utils.today()  # Expire daily
		]
		if item_codes:
			key_parts.append(hash(tuple(sorted(item_codes))))
		return ":".join(map(str, key_parts))
	
	def query_items_with_discount_optimized(self, start=0):
		"""Optimized version with user cache"""
		# For now, disable caching to fix pagination issue
		# The cache was causing problems because it was caching paginated results
		# and then applying additional pagination on top
		
		# Execute optimized query directly
		items, count = self._execute_discount_query_optimized(start)
		
		return items, count
	
	def _get_discount_order_by(self):
		"""Get ORDER BY clause for discount queries based on sort_order"""
		if hasattr(self, 'sort_order') and self.sort_order:
			if self.sort_order == "new_arrivals":
				return "creation DESC, discount_percent DESC"
			elif self.sort_order == "rating":
				return "ranking DESC, discount_percent DESC"
			elif self.sort_order == "price_low_to_high":
				return "price_list_rate ASC, discount_percent DESC"
			elif self.sort_order == "price_high_to_low":
				return "price_list_rate DESC, discount_percent DESC"
			elif self.sort_order == "relevance":
				return "ranking DESC, discount_percent DESC"
		
		# Default: sort by ranking (relevance), then by discount percentage
		return "ranking DESC, discount_percent DESC"
	
	def _get_filtered_item_codes(self):
		"""Get item codes that match current filters (excluding discount filter)"""
		conditions = []
		values = []
		
		for filter_item in self.filters:
			if isinstance(filter_item, list) and len(filter_item) >= 3:
				field, operator, value = filter_item[0], filter_item[1], filter_item[2]
				if field == "published":
					continue  # Skip the default published filter
				
				if operator == "=":
					conditions.append(f"`{field}` = %s")
					values.append(value)
				elif operator == "in" and isinstance(value, list):
					placeholders = ", ".join(["%s"] * len(value))
					conditions.append(f"`{field}` IN ({placeholders})")
					values.extend(value)
				elif operator == "not in" and isinstance(value, list) and value:
					# //// Neoffice multi-site: items restricted to other sites
					placeholders = ", ".join(["%s"] * len(value))
					conditions.append(f"`{field}` NOT IN ({placeholders})")
					values.extend(value)
		
		if not conditions:
			return None
		
		where_clause = " WHERE " + " AND ".join(conditions)
		sql = f"SELECT name FROM `tabWebsite Item` {where_clause} LIMIT 1000"
		
		results = frappe.db.sql(sql, values)
		return [r[0] for r in results] if results else None
	
	def _execute_discount_query_optimized(self, start):
		"""Optimized query using CTE for discounts"""
		price_list = self.settings.price_list
		if not price_list:
			# Fallback to regular query if no price list
			return self.query_items_with_regular_discount_flow(start)
		
		# //// Neoffice — the WHERE is where_conditions' (see there): this one read the filters
		# //// alone, so a ticked "discounted" listed the whole shop's discounted products on a
		# //// category page or under a search. Positional values now, in the order the SQL reads
		# //// them: the price list twice (the two joins), the WHERE, then the page.
		conditions, where_values = self.where_conditions("wi.")
		where_clause = " AND ".join(conditions) or "1=1"
		
		# Build field list
		field_list = ", ".join([f"wi.`{field}`" for field in self.fields])
		
		# Use CTE to pre-filter items with discounts
		# //// Neoffice — applies the selected discount threshold here too (c3ba312 "fix(shop): item group pages lost their own items, their secondary categories and the discount threshold"); see _discount_threshold_sql().
		# //// What the f-string inserts is built by the code, never by the caller: the fields of
		# //// self.fields, the WHERE of where_conditions (real columns only, every value a
		# //// placeholder), a float threshold and a fixed ORDER BY.
		# nosemgrep: frappe-semgrep-rules.rules.security.frappe-sql-format-injection
		sql = f"""
		WITH discounted_items AS (
			SELECT DISTINCT 
				wi.name,
				wi.item_code,
				wi.creation,
				GREATEST(
					COALESCE(
						(SELECT MAX(pr.discount_percentage)
						 FROM `tabPricing Rule Item Code` pri
						 INNER JOIN `tabPricing Rule` pr ON pr.name = pri.parent
						 WHERE pri.item_code = wi.item_code
						 AND pr.disable = 0
						 AND pr.selling = 1
						 AND pr.discount_percentage > 0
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
				COALESCE(ip.price_list_rate, 0) as price_list_rate,
				COALESCE(ip_mrp.price_list_rate, 0) as mrp
			FROM `tabWebsite Item` wi
			LEFT JOIN `tabItem Price` ip ON ip.item_code = wi.item_code 
				-- //// Neoffice — positional placeholders, in the order the values list them
				AND ip.price_list = %s
				AND ip.selling = 1
				-- //// Neoffice — the day of the site, not the server's (utils/site_day.py)
				AND (ip.valid_from IS NULL OR ip.valid_from <= {site_day()})
				AND (ip.valid_upto IS NULL OR ip.valid_upto >= {site_day()})
			LEFT JOIN `tabItem Price` ip_mrp ON ip_mrp.item_code = wi.item_code
				-- //// Neoffice — positional, see above
				AND ip_mrp.price_list != %s
				AND ip_mrp.selling = 1
				AND ip_mrp.price_list_rate > COALESCE(ip.price_list_rate, 0)
				-- //// Neoffice — the day of the site, not the server's (utils/site_day.py)
				AND (ip_mrp.valid_from IS NULL OR ip_mrp.valid_from <= {site_day()})
				AND (ip_mrp.valid_upto IS NULL OR ip_mrp.valid_upto >= {site_day()})
			WHERE {where_clause}
			-- //// Neoffice — discount threshold applied in SQL (c3ba31203f): the filter label promised N percent and less, the query returned every discount
			HAVING discount_percent > 0{self._discount_threshold_sql()}
		)
		SELECT 
			{field_list},
			di.discount_percent,
			di.price_list_rate,
			di.mrp,
			wi.creation
		FROM `tabWebsite Item` wi
		INNER JOIN discounted_items di ON di.name = wi.name
		ORDER BY {self._get_discount_order_by()}
		-- //// Neoffice — positional, see above
		LIMIT %s OFFSET %s
		"""
		
		# Add values for the query
		# //// Neoffice — positional (see the WHERE above)
		values = [price_list, price_list, *where_values, self.page_length, start]
		
		items = frappe.db.sql(sql, values, as_dict=True)
		
		# Get count using the same discount logic as main query
		# //// Neoffice — same discount threshold applied to the count query, see _discount_threshold_sql() (c3ba312 "fix(shop): item group pages lost their own items, their secondary categories and the discount threshold").
		count_sql = f"""
		WITH discounted_items AS (
			SELECT DISTINCT 
				wi.name,
				wi.item_code,
				wi.creation,
				GREATEST(
					COALESCE(
						(SELECT MAX(pr.discount_percentage)
						 FROM `tabPricing Rule Item Code` pri
						 INNER JOIN `tabPricing Rule` pr ON pr.name = pri.parent
						 WHERE pri.item_code = wi.item_code
						 AND pr.disable = 0
						 AND pr.selling = 1
						 AND pr.discount_percentage > 0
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
				) as discount_percent
			FROM `tabWebsite Item` wi
			LEFT JOIN `tabItem Price` ip ON ip.item_code = wi.item_code 
				-- //// Neoffice — positional placeholders, in the order the values list them
				AND ip.price_list = %s
				AND ip.selling = 1
				-- //// Neoffice — the day of the site, not the server's (utils/site_day.py)
				AND (ip.valid_from IS NULL OR ip.valid_from <= {site_day()})
				AND (ip.valid_upto IS NULL OR ip.valid_upto >= {site_day()})
			LEFT JOIN `tabItem Price` ip_mrp ON ip_mrp.item_code = wi.item_code
				-- //// Neoffice — positional, see above
				AND ip_mrp.price_list != %s
				AND ip_mrp.selling = 1
				AND ip_mrp.price_list_rate > COALESCE(ip.price_list_rate, 0)
				-- //// Neoffice — the day of the site, not the server's (utils/site_day.py)
				AND (ip_mrp.valid_from IS NULL OR ip_mrp.valid_from <= {site_day()})
				AND (ip_mrp.valid_upto IS NULL OR ip_mrp.valid_upto >= {site_day()})
			WHERE {where_clause}
			-- //// Neoffice — discount threshold applied in SQL (c3ba31203f): the filter label promised N percent and less, the query returned every discount
			HAVING discount_percent > 0{self._discount_threshold_sql()}
		)
		SELECT COUNT(DISTINCT name) FROM discounted_items
		"""
		
		# //// Neoffice — positional (see the WHERE above): the price list twice, then the WHERE
		count_values = [price_list, price_list, *where_values]
		count = frappe.db.sql(count_sql, count_values)[0][0]
		
		# Process items (add formatted prices, stock info, etc.)
		return self._process_discount_items(items), count
	
	def _process_discount_items(self, items):
		"""Process discount items to add formatted prices and other info"""
		cart_items = self.get_cart_items() if self.settings.enabled else []
		
		for item in items:
			# Format price info
			if item.get("price_list_rate"):
				from webshop.webshop.utils.utils import format_currency_value
				currency = frappe.db.get_single_value("Webshop Settings", "company") 
				if currency:
					currency = frappe.db.get_value("Company", currency, "default_currency") or "USD"
				else:
					currency = "USD"
				
				item["currency"] = currency
				item["formatted_price"] = format_currency_value(item.price_list_rate, currency=currency)
				if item.get("mrp") and item.mrp > item.price_list_rate:
					item["formatted_mrp"] = format_currency_value(item.mrp, currency=currency)
				
				if item.get("discount_percent"):
					item["discount_percent"] = flt(item.discount_percent)
					item["discount"] = f"{int(item.discount_percent)}% OFF"
			
			# Add stock info
			if self.settings.show_stock_availability:
				self.get_stock_availability(item)
			
			# Check cart and wishlist status
			item.in_cart = item.item_code in cart_items
			item.wished = frappe.db.exists("Wishlist Item", {"item_code": item.item_code, "parent": frappe.session.user})
			
			# Add loyalty points information if enabled
			if self.settings.enable_loyalty_points and (frappe.session.user != "Guest" or self.settings.show_loyalty_points_for_guests):
				if item.get("formatted_price") and item.get("price_list_rate"):
					customer = frappe.session.user if frappe.session.user != "Guest" else None
					loyalty_info = format_loyalty_points_message(item.item_code, item.price_list_rate, 1, customer)
					if loyalty_info and loyalty_info.get("earned_text"):
						item.loyalty_points_html = loyalty_info["earned_text"]
			
			# Clean up temporary fields
			for field in ["price_list_rate", "mrp"]:
				if field in item:
					del item[field]
		
		return items

# //// Neoffice — added helper. ▼▼▼
# //// 🔴 A course sold at 90 or at 140 depending on the access duration printed
# //// "CHF 90.00" on its tile: the cheapest price shown as THE price, and the customer
# //// found out the rest on the product page. It becomes "from CHF 90.00"
# //// (7eab718951 / 631cc99177 / d960fe3968, 2026-08-03).
# //// Applied to `formatted_price` where the search engine builds it: the grid, the
# //// list and the search each render in their own JavaScript, and this is the only
# //// place all three share — so the tile, the search and the carousels agree.
# //// Silent when the training app is absent: a shop without courses must not depend
# //// on it.
# //// (The rationale used to live in the function's docstring, in French; RULE #00 —
# //// it is fork-divergence prose, so it belongs in the marker.) ▲▲▲
def prefix_from_when_several_offers(item) -> None:
	# //// Neoffice — see the block above.
	"""Prefix the formatted price with « from » when the item sells at several prices."""
	# //// Neoffice — see the block above.
	if not item.get("formatted_price"):
		return
	try:
		from lms.lms.neoffice_commerce import course_offer_count
	except ImportError:
		return
	if course_offer_count(item.get("item_code")) > 1:
		item["formatted_price"] = frappe._("from") + " " + item["formatted_price"]


# //// Neoffice — added helper (no upstream equivalent). ▼▼▼
# //// A bookable service is not added to the cart from a tile.
# //// 🔴 Jérémy, 2026-08-05, screenshot in hand: *"from the tile I could add to the
# //// cart and I should not, you book…"*. He is right, and it is worse than a label:
# //// the cart was receiving an hour of tuition **with no hour**. No slot held,
# //// nothing on the planning, the teacher does not know they are working — and the
# //// same slot is sold again that same evening. This is exactly the fault the POS
# //// study names: *selling a bookable item like an ordinary one is a bug, not a
# //// shortcut*. The tile therefore links to the product page, where the moment is
# //// picked.
# //// One query per PAGE, not one per tile: the catalogue shows twenty at a time, and
# //// twenty round trips for a question that has the same answer for everyone is
# //// twenty too many.
# //// (The rationale used to live in the function's docstring, in French; RULE #00 —
# //// it is fork-divergence prose, so it belongs in the marker.) ▲▲▲
def mark_if_bookable(item) -> None:
	"""Flag the items that are booked on their product page rather than added to the cart."""
	code = item.get("item_code")
	if not code:
		return
	if getattr(frappe.local, "_neo_bookable_items", None) is None:
		try:
			frappe.local._neo_bookable_items = set(
				frappe.get_all("Booking Profile", filters={"enabled": 1}, pluck="item")
			)
		except Exception:
			frappe.local._neo_bookable_items = set()
	if code in frappe.local._neo_bookable_items:
		item["bookable"] = 1


# //// Neoffice — added (2026-09-14): how many products of this site carry a discount right
# //// now, for the figure next to the "discounted only" toggle. One COUNT with the listing's
# //// own joins (the site's price list, a dearer list, the pricing rules) over the standing
# //// conditions — the same query the toggle runs when ticked, without the page. It is read
# //// through a short cache (listing_context.count_discounted): a figure that may lag a few
# //// minutes, never a join on every catalogue view.
# //// Neoffice — added (2026-09-24), see ProductQuery._condition_sql.
def _is_column(doctype, fieldname):
	"""Is `fieldname` a column of `doctype`'s table?"""
	from frappe.model import data_fieldtypes, default_fields, optional_fields

	if not isinstance(fieldname, str) or not fieldname or fieldname == "doctype":
		return False
	if fieldname in default_fields or fieldname in optional_fields:
		return True
	try:
		df = frappe.get_meta(doctype, cached=True).get_field(fieldname)
	except frappe.DoesNotExistError:
		return False
	return bool(df and df.fieldtype in data_fieldtypes)


# //// Neoffice — upstream's closing `if self.filter_with_discount:` block (a `result[: self.page_length]` slice whose value is thrown away) is not carried by our rewritten listing.
def count_discounted_items(locked_field_filters=None, item_group=None):
	engine = ProductQuery()
	price_list = engine.settings.price_list
	if not price_list:
		return 0
	# //// Neoffice — within the listing's locked facets and category (2026-09-24): the toggle
	# //// of a category page counted the whole catalogue's discounted products
	if locked_field_filters:
		engine.build_fields_filters(locked_field_filters)
	if item_group:
		engine.build_item_group_filters(item_group)
	where_clause, values = engine.base_where_clause()
	return cint(frappe.db.sql(engine._discounted_count_sql(where_clause), [price_list, price_list, *values])[0][0])
