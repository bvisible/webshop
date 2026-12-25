# //// Neoffice — json + quote build the /all-products?field_filters=… link a Select
# //// card points to, in _select_cards() below (ccce63886e "fix(shop-by-category):
# //// un filtre Select ne fait plus tomber la page entière").
import json
from urllib.parse import quote

import frappe
from frappe import _

sitemap = 1


def get_context(context):
	# //// Neoffice — the categories and the brands are the catalogue too: see catalogue_is_closed in
	# //// website_item.py
	from webshop.webshop.doctype.website_item.website_item import refuse_a_closed_catalogue

	refuse_a_closed_catalogue()
	context.body_class = "product-page"
	# //// Neoffice — themes print context.title as the visible heading and as the last
	# //// breadcrumb, and Frappe defaults it to the route name: a French shop read
	# //// "Shop By Category" on screen while its browser tab said "Catégories et marques".
	# //// Same fix as build_listing_context() already carries for /all-products.
	context.title = _("Category and Brands")
	context.parents = [{"name": _("Home"), "route": "/"}]
	# //// Neoffice — the page had no canonical and no description (2026-09-24, #691, D15).
	from webshop.webshop.multi_site import site_url
	from webshop.webshop.seo.meta import catalogue_summary, summary_description
	from webshop.webshop.seo.site import shop_name
	from webshop.webshop.utils import spellings  # //// Neoffice — added file, see its docstring

	context.canonical_url = site_url("shop-by-category")
	# //// Neoffice — the search box finds a name in every way it is written (utils/spellings.py)
	context.spellings_script = spellings.page_script()
	_total, _brands = catalogue_summary()
	if _total:
		_name = shop_name()
		# //// Neoffice — the context keeps suite's "{0} à {1}" (a time) away from this string.
		_subject = _("{0} at {1}", context="Shop name in a page description").format(context.title, _name) if _name else context.title
		context.metatags = frappe._dict(context.get("metatags") or {})
		context.metatags["description"] = summary_description(_subject, _total, _brands)

	settings = frappe.get_cached_doc("Webshop Settings")
	context.categories_enabled = settings.enable_field_filters

	if context.categories_enabled:
		categories = [row.fieldname for row in settings.filter_fields]
		context.tabs = get_tabs(categories)

	if settings.slideshow:
		context.slideshow = get_slideshow(settings.slideshow)
	
	context.no_cache = 1

	# //// Neoffice — a visitor who signs in here keeps the cart they filled as a guest: the
	# //// two carts are merged (e0435e0dd6, 2025-06-26).
	from webshop.webshop.shopping_cart.guest_cart import check_and_merge_guest_cart
	check_and_merge_guest_cart()

def get_slideshow(slideshow):
	values = {"show_indicators": 1, "show_controls": 1, "rounded": 1, "slider_name": "Categories"}
	slideshow = frappe.get_cached_doc("Website Slideshow", slideshow)
	slides = slideshow.get({"doctype": "Website Slideshow Item"})
	for index, slide in enumerate(slides, start=1):
		values[f"slide_{index}_image"] = slide.image
		values[f"slide_{index}_title"] = slide.heading
		values[f"slide_{index}_subtitle"] = slide.description
		values[f"slide_{index}_theme"] = slide.get("theme") or "Light"
		values[f"slide_{index}_content_align"] = slide.get("content_align") or "Centre"
		values[f"slide_{index}_primary_action"] = slide.url

	return values


def get_tabs(categories):
	# //// Neoffice — the block no longer carries a title. It used to repeat
	# //// _("Category and Brands"), which the page header already prints as the H1 AND
	# //// as the last breadcrumb: the same three words three times, and 53 px of empty
	# //// page before anything useful. `title` is optional in Frappe's "Section with
	# //// Tabs" template, so dropping it drops the <h2> — index.js anchors its toolbar
	# //// on the tab block instead of on that heading.
	tab_values = {}

	categorical_data = get_category_records(categories)
	# //// Neoffice — fetched here so the loop below can read each tab field's own
	# //// label instead of unscrubbing the fieldname (see the marker a few lines down;
	# //// ccce63886e "fix(shop-by-category): un filtre Select ne fait plus tomber la page entière").
	website_item_meta = frappe.get_meta("Website Item", cached=True)
	for index, tab in enumerate(categorical_data, start=1):
		# //// Neoffice — the tab takes the field's own label, translated. Upstream prints
		# //// frappe.unscrub(fieldname), which on a French shop reads "Item Condition"
		# //// next to "Catégorie" and "Marque" — and a fieldname is not a label anyway.
		df = website_item_meta.get_field(tab)
		tab_values[f"tab_{index + 1}_title"] = _(df.label) if df and df.label else frappe.unscrub(tab)
		# pre-render cards for each tab
		tab_values[f"tab_{index + 1}_content"] = frappe.render_template(
			"webshop/www/shop-by-category/category_card_section.html",
			{"data": categorical_data[tab], "type": tab},
		)
	return tab_values


# //// Neoffice — added with the Select branch above.
def _visible_item_filters():
	"""The catalogue's own scope, as the sidebar facets apply it.

	Published, visible on this site, gift cards out when the shop does not sell one,
	variants out when the shop hides them — `ProductFiltersBuilder.get_field_filters`
	builds every facet from exactly this.
	"""
	# //// Neoffice — the body moved to product_data_engine/catalogue_scope.py (2026-09-24): the
	# //// sitemaps and the SEO descriptions need the same scope, and a second copy is how the
	# //// page and the facets drifted apart before. A sold used unit stays out (2026-09-14).
	from webshop.webshop.product_data_engine.catalogue_scope import visible_item_filters

	return visible_item_filters()


# //// Neoffice — added with the Select branch above.
def _carried_counts(fieldname):
	"""{value: how many items the catalogue can show carry it}.

	A card is a promise that there is something behind it. `show_in_website` says a
	record MAY appear on the shop, never that the shop has anything to put in it —
	and the sidebar facets, built from the items themselves, never listed those. The
	two had drifted: on a B2B shop with gift cards switched off, the first card of
	this page read "Carte cadeau" and led to an empty catalogue, while the sidebar
	right beside it did not offer the group at all (a reseller site, 2026-09-10).

	The figure is what the card shows next to its name, the way the sidebar facets
	print theirs — and it is the same count, since the scope is the same.
	"""
	rows = frappe.get_all(
		"Website Item",
		fields=[fieldname, {"COUNT": "name", "as": "total"}],
		filters=_visible_item_filters(),
		group_by=fieldname,
	)
	return {row.get(fieldname): row.total for row in rows if row.get(fieldname)}


# //// Neoffice — added with the Select branch above.
def _carried_values(fieldname):
	"""Just the values, when the count is of no use to the caller."""
	return set(_carried_counts(fieldname))


# //// Neoffice — added. A category with no image of its own drew its initials: on a shop none of
# //// whose 234 categories has one, this page was a wall of letters. The catalogue has the
# //// pictures, so a card shows a product of the category.
def _product_photos():
	"""[(lft of a group, a photograph)] in tree order: the best ranked pictured product of each group.

	Public files only: a picture under /private would answer 403 to a visitor.
	"""
	rows = frappe.get_all(
		"Website Item",
		filters={**_visible_item_filters(), "website_image": ["like", "/files/%"]},
		fields=["item_group", "website_image"],
		order_by="ranking desc, creation desc",
	)
	photos = {}
	for row in rows:
		photos.setdefault(row.item_group, row.website_image)
	groups = frappe.get_all("Item Group", filters={"name": ("in", list(photos))}, fields=["name", "lft"])
	return sorted((group.lft, photos[group.name]) for group in groups)


def _photo_of(group, photos):
	"""The group's own product first, else the first one under it: its lft comes first in the tree."""
	return next((photo for lft, photo in photos if group.lft <= lft <= group.rgt), None)


# //// Neoffice — added with the Select branch above.
def _select_cards(fieldname):
	"""Cards for a Select filter field: the values published items actually carry.

	Listing every option of the field would offer "Refurbished" on a shop that has
	never sold one, and the card would lead to an empty catalogue. The scope is the
	sidebar facet's own (see `_visible_item_filters`). Each card links to the
	catalogue already filtered on its value.
	"""
	from webshop.webshop.product_data_engine.filters import select_facet_is_useful

	counts = _carried_counts(fieldname)
	values = set(counts)
	# //// Neoffice — the sidebar's own rule: no cards when the field offers no choice,
	# //// so the page and the facets stop disagreeing.
	if not select_facet_is_useful(fieldname, values):
		return []

	# The card reads in the visitor's language; the link carries the value stored on
	# the item, which is what the catalogue filters on.
	return [
		frappe._dict(
			name=_(value),
			value=value,
			count=counts[value],
			route="/all-products?field_filters=" + quote(json.dumps({fieldname: [value]})),
		)
		for value in sorted(values, key=lambda v: _(v))
	]


# //// Neoffice — added. A private file reaches a visitor as a broken picture (brand logos uploaded as
# //// private): the card then falls back the way a record with no image does.
def _public_image(url):
	return None if (url or "").startswith("/private/") else url


def get_category_records(categories):
	categorical_data = {}
	website_item_meta = frappe.get_meta("Website Item", cached=True)

	for category in categories:
		df = website_item_meta.get_field(category)
		# //// Neoffice — a filter field that no longer exists on Website Item is skipped
		# //// rather than crashing the page for everyone.
		if df is None and category != "item_group":
			continue
		# //// Neoffice — a Select filter field has no linked doctype: its options ARE the
		# //// values. The Condition field the second-hand feature added (New / Refurbished /
		# //// Second-hand) is one, and this branch used to read `.options` as a doctype name,
		# //// so frappe.get_meta("New\nRefurbished\nSecond-hand") raised DoesNotExistError
		# //// and the whole page answered 403 — "Non autorisé" — to every visitor, signed in
		# //// or not. Reported 2026-09-10 on a reseller site, reproduced on osiris.
		# //// The facets already handled Select (product_data_engine/filters.py); this page
		# //// never learned to.
		if df is not None and df.fieldtype == "Select":
			cards = _select_cards(category)
			if cards:
				categorical_data[category] = cards
			continue
		if category == "item_group":
			# //// Neoffice — lft/rgt added to the fetched fields: the subtree-carries-items
			# //// check a few lines below (_carried_values) needs them to test whether a
			# //// group or any of its descendants falls inside a range that actually has
			# //// published items (bd4341c282 "fix(shop-by-category): une vignette qui ne
			# //// mène nulle part disparaît").
			groups = frappe.db.get_all(
				"Item Group",
				filters={"show_in_website": 1},
				# //// Neoffice — see the marker above: lft/rgt added here for the
				# //// subtree-carries-items check (bd4341c282).
				fields=["name", "parent_item_group", "is_group", "image", "route", "lft", "rgt"],
			)
			# //// Neoffice — a group the catalogue can show nothing in gets no card, and
			# //// the one that stays says how much it holds. A group counts what its whole
			# //// subtree carries, not what sits directly in it — the facet keeps a group
			# //// carrying items AND its ancestors, so a parent whose children hold the
			# //// products has to answer for them. See _carried_counts() for what the rule
			# //// cost before it existed.
			carried = _carried_counts("item_group")
			edges = [
				(row.lft, carried[row.name])
				for row in frappe.get_all(
					"Item Group", filters={"name": ("in", list(carried))}, fields=["name", "lft"]
				)
			]
			# //// Neoffice — a product stands in for a category that has no image, see _product_photos().
			photos = _product_photos()
			kept = []
			for group in groups:
				total = sum(count for lft, count in edges if group.lft <= lft <= group.rgt)
				if total:
					group.count = total
					# //// Neoffice — see _product_photos(): the image of the category wins, a product stands in for it.
					group.image = _public_image(group.image) or _photo_of(group, photos)
					kept.append(group)
			# //// Neoffice — each card says the category as the visitor reads it (`label`, multilingual lot 14);
			# //// `name` stays what the card filters on.
			from webshop.webshop.utils.localized import label_rows

			categorical_data["item_group"] = label_rows("Item Group", kept)
		else:
			# //// Neoffice — `doctype` was read from the loop above without ever being
			# //// initialised: a Table MultiSelect whose child has no mandatory Link left it
			# //// unbound (UnboundLocalError), or carried the PREVIOUS tab's doctype.
			doctype = None
			field_type = df.fieldtype

			# //// Neoffice — see the marker above: `df` replaces the repeated
			# //// get_field(category) calls this branch used to make.
			if field_type == "Table MultiSelect":
				child_doc = df.options
				for field in frappe.get_meta(child_doc, cached=True).fields:
					if field.fieldtype == "Link" and field.reqd:
						doctype = field.options
			else:
				# //// Neoffice — see the marker above: `df` replaces the repeated
				# //// get_field(category) calls this branch used to make.
				doctype = df.options

			fields = ["name"]

			# //// Neoffice — a filter field pointing at a doctype that no longer exists used to
			# //// raise here, OUTSIDE the try below, and the page answered 403 to everyone. One
			# //// misconfigured filter now costs its own tab, not the whole page.
			try:
				meta = frappe.get_meta(doctype, cached=True) if doctype else None
			except frappe.DoesNotExistError:
				meta = None
			if not meta:
				continue
			if meta.get_field("image"):
				fields += ["image"]

			filters = {}
			if meta.get_field("show_in_website"):
				filters = {"show_in_website": 1}

			elif meta.get_field("custom_show_in_website"):
				filters = {"custom_show_in_website": 1}

			# //// Neoffice — the get_all call itself is now wrapped too: a doctype that
			# //// exists but whose table or column is missing costs only this tab, not the
			# //// whole page (ccce63886e "fix(shop-by-category): un filtre Select ne fait
			# //// plus tomber la page entière").
			try:
				rows = frappe.db.get_all(doctype, fields=fields, filters=filters or None)
			except BaseException:
				# //// Neoffice — the DocType name is injected into a translated template: translate it too.
				frappe.throw(_("DocType {} not found").format(_(doctype)))

			# //// Neoffice — same rule as the item groups above: a brand or a collection
			# //// nothing published carries led to an empty catalogue, and the sidebar
			# //// facet never offered it. A Table MultiSelect is left alone — its values
			# //// live in a child table, not in a column of Website Item.
			if field_type == "Link":
				carried = _carried_counts(category)
				rows = [row for row in rows if row.name in carried]
				for row in rows:
					row.count = carried[row.name]
			# //// Neoffice — a brand card leads to the brand's page (#691 lot 2). It had no address
			# //// in its HTML (href="#"): the click opened the filtered catalogue, a crawler nothing.
			if doctype == "Brand":
				from webshop.webshop.product_data_engine.brand_pages import brand_page_routes

				routes = brand_page_routes()
				for row in rows:
					row.route = routes.get(row.name)
			# //// Neoffice — a brand card says the brand as the visitor reads it (lot 14), see the item groups above.
			if doctype in ("Brand", "Item Group"):
				from webshop.webshop.utils.localized import label_rows

				label_rows(doctype, rows)
			# //// Neoffice — see _public_image(): the card draws its initials instead of a broken picture.
			for row in rows:
				if row.get("image"):
					row.image = _public_image(row.image)
			categorical_data[category] = rows

	return categorical_data
