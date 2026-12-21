# //// Neoffice — added file (no upstream equivalent): what the outside world may know of a
# //// product on the site being served. neoffice-maintenance#691 (lot 1, D8), 2026-09-24.
"""Product facts: one reading of a product for every machine that describes it.

The product page's structured data reads them today, the Merchant Center feed will tomorrow,
and Google compares both with the page: an item is refused over a cent or an "in stock" of
difference. So nothing here recomputes what the page computed. The price is the one
`get_product_info_for_website` returned and the buy column printed, the struck price the
one it printed struck, the stock the shop's rule (availability.py), the pictures the
gallery's, the rating and the reviews the reviews block's. A fact the page does not show is
not declared.
"""

import re
from datetime import datetime

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, now_datetime

from webshop.webshop.seo.text import html_to_text

# Identifiers a barcode can carry, by length (GS1): the most specific property name wins.
GTIN_PROPERTIES = {8: "gtin8", 12: "gtin12", 13: "gtin13", 14: "gtin14"}
# Item Barcode types that name a GTIN symbology: a row typed so is the merchant saying "this is
# the product's EAN", and wins over an untyped row, which may hold a code of the shop's own.
# "EAN-12" is what ERPNext 15 calls the EAN of 13 digits; ERPNext 16 renames it "EAN-13" and adds "GTIN-14".
GTIN_BARCODE_TYPES = {
	"EAN",
	"EAN-8",
	"EAN-12",
	"EAN-13",
	"UPC",
	"UPC-A",
	"GTIN",
	"GTIN-14",
	"GS1",
	"JAN",
	"ISBN",
	"ISBN-13",
}
# Types whose codes are never a GTIN. They carry their own check character, and one code in ten
# passes GS1's check digit by chance: a pharmacy number, a free Code 39, an 8-character ISSN.
NOT_GTIN_BARCODE_TYPES = {"CODE-39", "PZN", "ISBN-10", "ISSN"}
MAX_IMAGES = 10
MAX_REVIEWS = 4  # what the reviews block shows


def product_facts(doc, context) -> frappe._dict:
	"""Everything the structured data of a product page may say, from the page's own context."""
	from webshop.webshop.multi_site import site_url
	from webshop.webshop.seo.availability import schema_availability

	cart_settings = context.shopping_cart.cart_settings
	url = site_url(doc.route)
	# A model's page, and each of its variants' pages, declare the model's ProductGroup
	# (seo/variants.py, decision D-1): the page's graph is the group, and nothing else is read.
	model = context.get("group_model")
	group = group_facts(doc, context, model) if model else None
	if group:
		return frappe._dict(url=url, group=group)
	return frappe._dict(
		url=url,
		name=doc.web_item_name,
		sku=schema_sku(doc.item_code),
		brand=doc.brand or "",
		description=html_to_text(doc.web_long_description or doc.description or "", 5000),
		images=[absolute_url(image) for image in gallery_images(doc, context)],
		category=category_path(doc.item_group),
		identifiers=product_identifiers(doc.item_code),
		properties=specifications(doc),
		offer=offer_facts(doc, context, url, schema_availability(doc.item_code, cart_settings)),
		rating=rating_facts(context),
		reviews=review_facts(context),
		videos=video_facts(doc),
	)


def schema_sku(item_code: str) -> str:
	"""The item code without whitespace: Google refuses a sku that carries any (2024-02-09)."""
	return re.sub(r"\s+", "", item_code or "")


def gallery_images(doc, context) -> list[str]:
	"""The pictures the gallery shows (item_image.html), in its order: the slideshow when the
	item has one, else its website image."""
	slides = [slide.get("image") for slide in context.get("slides") or [] if slide.get("image")]
	images = slides or ([doc.website_image] if doc.website_image else [])
	return list(dict.fromkeys(images))[:MAX_IMAGES]


def category_path(item_group: str | None) -> str:
	"""The item group and its published ancestors, as the breadcrumb names them: "Shoes > Trail"."""
	if not item_group:
		return ""
	bounds = frappe.db.get_value("Item Group", item_group, ["lft", "rgt"], as_dict=True)
	if not bounds:
		return ""
	groups = frappe.get_all(
		"Item Group",
		filters={"lft": ("<=", bounds.lft), "rgt": (">=", bounds.rgt), "show_in_website": 1},
		fields=["name", "lft"],
		order_by="lft asc",
	)
	return " > ".join(group.name for group in groups if group.lft != 1)


# How a buyer names each GTIN in the product's characteristics
IDENTIFIER_LABELS = {"gtin8": "EAN", "gtin13": "EAN", "gtin12": "UPC", "gtin14": "GTIN"}


def identifier_rows(identifiers: dict) -> list[tuple[str, str]]:
	"""The product's codes as its characteristics list them: the GTIN, named as a buyer knows it,
	then the manufacturer's reference."""
	rows = [(IDENTIFIER_LABELS[key], value) for key, value in identifiers.items() if key in IDENTIFIER_LABELS]
	if identifiers.get("mpn"):
		rows.append((_("Manufacturer's reference"), identifiers["mpn"]))
	return rows


def shown_identifiers(item_code: str | None, settings) -> list[tuple[str, str]]:
	"""The codes the product page prints in its characteristics (Webshop Settings,
	show_product_identifiers). A search for an EAN or a manufacturer's reference only finds a page
	whose text says it: the structured data alone does not make the page come up. Google Shopping
	and the structured data receive them whatever the switch says."""
	if not item_code or not cint(settings.get("show_product_identifiers")):
		return []
	return identifier_rows(product_identifiers(item_code))


def product_identifiers(item_code: str) -> dict:
	"""GTIN (only one whose check digit is right) and manufacturer part number, from the item."""
	return bulk_identifiers([item_code]).get(item_code) or {}


def bulk_identifiers(item_codes) -> dict[str, dict]:
	"""product_identifiers of several items (a model's variants) in three queries at most."""
	codes = list(dict.fromkeys(code for code in item_codes or [] if code))
	if not codes:
		return {}
	items = {
		row.name: row
		for row in frappe.get_all(
			"Item", filters={"name": ["in", codes]}, fields=["name", "stock_uom", "default_manufacturer_part_no"]
		)
	}
	barcodes = {}
	for row in frappe.get_all(
		"Item Barcode",
		filters={"parent": ["in", codes], "parenttype": "Item"},
		fields=["parent", "barcode", "barcode_type", "uom"],
		order_by="parent asc, idx asc",
	):
		barcodes.setdefault(row.parent, []).append(row)
	part_numbers = manufacturer_part_numbers(
		[code for code, item in items.items() if not (item.default_manufacturer_part_no or "").strip()]
	)
	found = {code: {} for code in codes}
	for code, item in items.items():
		gtin = product_gtin(barcodes.get(code) or [], item.stock_uom)
		if gtin:
			found[code][GTIN_PROPERTIES[len(gtin)]] = gtin
		mpn = (item.default_manufacturer_part_no or "").strip() or part_numbers.get(code)
		if mpn:
			found[code]["mpn"] = mpn
	return found


def manufacturer_part_numbers(item_codes) -> dict[str, str]:
	"""The manufacturer's part number of items whose Item carries none: ERPNext copies it to the
	Item only from the manufacturer row ticked as default, so an item whose only row was never
	ticked declared no MPN. The first row that has a number, the default first, else the oldest.
	Never a supplier's reference (Item Supplier): Google reserves `mpn` for the manufacturer's."""
	if not item_codes:
		return {}
	found = {}
	for row in frappe.get_all(
		"Item Manufacturer",
		filters={"item_code": ["in", list(item_codes)], "manufacturer_part_no": ["is", "set"]},
		fields=["item_code", "manufacturer_part_no"],
		order_by="is_default desc, creation asc",
	):
		number = (row.manufacturer_part_no or "").strip()
		if number:
			found.setdefault(row.item_code, number)
	return found


def product_gtin(barcodes, stock_uom: str) -> str | None:
	"""The product's one GTIN among its Item Barcode rows, in the table's order: the first valid
	row the merchant typed as a GTIN symbology, else the first valid untyped one.

	A trade item has one GTIN; two would describe two products. The old reading kept the first
	code of each length, so an internal 8-digit code that passed the check digit by chance sat
	next to the real EAN-13 in the page's markup.
	"""
	untyped = None
	for row in barcodes:
		# a barcode of another unit (a carton of twelve) is not this product's
		if row.uom and row.uom != stock_uom:
			continue
		kind = (row.barcode_type or "").upper()
		if kind in NOT_GTIN_BARCODE_TYPES:
			continue
		# Google wants the digits alone; a code typed with its groups ("400 6381 33393-1") is one
		code = re.sub(r"[\s-]+", "", row.barcode or "")
		if not valid_gtin(code):
			continue
		if kind in GTIN_BARCODE_TYPES:
			return code
		untyped = untyped or code
	return untyped


def valid_gtin(code: str) -> bool:
	"""A GTIN-8, 12, 13 or 14 that Google accepts: its GS1 check digit is right, and it is not a
	number GS1 keeps off the market (restricted_gtin)."""
	if not code or not code.isdigit() or len(code) not in GTIN_PROPERTIES or not int(code):
		return False
	digits = [int(char) for char in code]
	body, check = digits[:-1], digits[-1]
	total = sum(digit * (3 if position % 2 == 0 else 1) for position, digit in enumerate(reversed(body)))
	return (10 - total % 10) % 10 == check and not restricted_gtin(code)


def restricted_gtin(code: str) -> bool:
	"""A number GS1 reserves for use inside one company or one country, or for coupons: it names no
	product on the market, and Google refuses it (Merchant Center, the gtin attribute).

	A GTIN-8 is restricted when it starts with 0 or 2 (RCN-8). A longer one is read on its GS1
	prefix, once right-aligned on 14 digits, the form GS1 stores every GTIN in (a UPC gains a
	leading zero, a GTIN-14 keeps its packaging digit in front): 2 (codes a shop prints itself,
	weighed articles), 02 and 04 (the same for a UPC), 05 (UPC coupons), 98 and 99 (coupons,
	refund receipts). ISBN (978, 979) and ISSN (977) are real GTINs.
	"""
	if len(code) == 8:
		return code[0] in "02"
	fourteen = code.zfill(14)
	return fourteen[1] == "2" or fourteen[1:3] in ("02", "04", "05", "98", "99")


def gtin_problem(code: str) -> str | None:
	"""Why a barcode is no GTIN Google accepts, for the merchant: "length" (not 8, 12, 13 or 14
	digits: a code of the shop's own), "check_digit", "coupon" or "restricted"; None when it is one."""
	if not code or not code.isdigit() or len(code) not in GTIN_PROPERTIES or not int(code):
		return "length"
	if restricted_gtin(code):
		coupon = len(code) != 8 and code.zfill(14)[1:3] in ("05", "98", "99")
		return "coupon" if coupon else "restricted"
	if not valid_gtin(code):
		return "check_digit"
	return None


def barcode_problem(item_code: str, stock_uom: str | None = None) -> frappe._dict | None:
	"""The first of an item's barcodes that is no usable GTIN, and why (gtin_problem), for an item
	that declares none: the SEO score tells the merchant what to correct. None without barcodes."""
	for row in frappe.get_all(
		"Item Barcode",
		filters={"parent": item_code, "parenttype": "Item"},
		fields=["barcode", "barcode_type", "uom"],
		order_by="idx asc",
	):
		if (row.barcode_type or "").upper() in NOT_GTIN_BARCODE_TYPES:
			continue
		code = re.sub(r"[\s-]+", "", row.barcode or "")
		if not code:
			continue
		problem = gtin_problem(code)
		if problem:
			return frappe._dict(barcode=code, problem=problem)
		if row.uom and stock_uom and row.uom != stock_uom:
			return frappe._dict(barcode=code, problem="other_unit", uom=row.uom)
	return None


def specifications(doc) -> list[tuple[str, str]]:
	"""The characteristics the page lists (item_specifications.html), as name and text."""
	found = []
	for row in doc.get("website_specifications") or []:
		name = (row.get("label") or "").strip()
		value = html_to_text(row.get("description") or "", 300)
		if name and value:
			found.append((name, value))
	return found


def offer_facts(doc, context, url: str, availability: str) -> frappe._dict | None:
	"""The offer the buy column shows, or None when it shows no price: prices hidden, hidden
	from a visitor, a gift card (the buyer chooses its amount), no price on the list."""
	from webshop.webshop.utils.used_items import condition_schema_url

	cart_settings = context.shopping_cart.cart_settings
	price = (context.shopping_cart.get("product_info") or {}).get("price") or {}
	if not cart_settings.get("show_price") or not price:
		return None
	if doc.get("is_gift_card"):
		return None
	# A model's page prints no price: its buy column is the variant selector, which prices a
	# variant once one is chosen (item_details.html). Declaring the cheapest variant's price
	# here was the mismatch Google refuses — measured on osiris, a polo's page offering 39.00
	# in its JSON-LD and nowhere in its HTML (2026-09-24). The variants' own offers belong in
	# a ProductGroup (decision D-1 of the SEO plan).
	if doc.get("has_variants"):
		return None
	# item_add_to_cart.html prints price_list_rate × conversion_factor as THE price
	amount = flt(price.get("price_list_rate")) * flt(price.get("conversion_factor") or 1)
	if amount <= 0:
		return None
	offer = frappe._dict(
		url=url,
		price=flt(amount, 2),
		currency=price.get("currency") or "",
		availability=availability,
		condition=condition_schema_url(doc.get("item_condition")),
		struck_price=None,
		valid_from=None,
		valid_until=None,
	)
	# The struck price is printed only when formatted_mrp is: then it is real, the list price
	# before the shop's own rule (PBV art. 16 wants a comparison price that was really asked).
	struck = flt(price.get("mrp"))
	if price.get("formatted_mrp") and struck > offer.price:
		offer.struck_price = flt(struck, 2)
		offer.valid_from = _schema_datetime(price.get("valid_from"))
		until = _schema_datetime(price.get("valid_upto"))
		# a date gone by makes Google drop the listing: only a sale still running has an end
		if until and getdate(price.get("valid_upto")) >= getdate(now_datetime()):
			offer.valid_until = until
	return offer


def group_facts(doc, context, model_code) -> frappe._dict | None:
	"""The ProductGroup of a model's page, which its variants' pages declare too (Google asks for
	the same markup on duplicates). It holds the model's name, text, pictures and reviews, and one
	product per variant the page sells. Each variant carries the offer this visitor sees on
	choosing it: the selector's footer, or the page opened on `?variant=`, which the server prints."""
	from frappe.website.doctype.website_slideshow.website_slideshow import get_slideshow

	from webshop.webshop.multi_site import site_url
	from webshop.webshop.seo.feeds.google import attribute_map
	from webshop.webshop.seo.variants import (
		model_page_name,
		offered_variants,
		schema_attributes,
		variant_label,
		variant_link,
	)
	from webshop.webshop.utils.used_items import condition_schema_url

	cart_settings = context.shopping_cart.cart_settings
	if doc.item_code == model_code:
		model, model_context, rows = doc, context, context.get("model_variants")
	else:
		name = model_page_name(model_code)
		if not name:
			return None
		model = frappe.get_doc("Website Item", name)
		# //// Neoffice — multilingual lot 1 (neoffice-maintenance#2029): the model's JSON-LD speaks the page's language
		from webshop.webshop.utils.localized import localize_rows

		localize_rows("Website Item", [model], ["web_item_name", "web_long_description"])
		# the model page's own pictures and reviews: a variant's page shows its own
		model_context = frappe._dict(shopping_cart=context.shopping_cart)
		if model.slideshow:
			model_context.update(get_slideshow(model))
		if cart_settings.get("enable_reviews"):
			from webshop.webshop.doctype.item_review.item_review import get_item_reviews

			model_context.update(get_item_reviews(model.name))
		rows = None
	if rows is None:
		rows = offered_variants(model_code, cart_settings)
	if not rows:
		return None
	url = site_url(model.route)
	images = [absolute_url(image) for image in gallery_images(model, model_context)]
	mapping = attribute_map(cart_settings)
	identifiers = bulk_identifiers([row.item_code for row in rows])
	variants, varies_by = [], []
	for row in rows:
		properties, others = schema_attributes(row.choices, mapping)
		varies_by.extend(name for name in properties if name not in varies_by)
		condition = condition_schema_url(row.condition or model.get("item_condition"))
		variants.append(
			frappe._dict(
				name=variant_label(model.web_item_name, row.choices),
				sku=schema_sku(row.item_code),
				identifiers=identifiers.get(row.item_code) or {},
				# a variant without a picture shows the model's (utils/variant_image.py)
				image=absolute_url(row.image) if row.image else (images[0] if images else None),
				properties=properties,
				others=others,
				offer=variant_offer(row, variant_link(url, row.item_code), condition),
			)
		)
	return frappe._dict(
		url=url,
		group_id=schema_sku(model_code),
		name=model.web_item_name,
		brand=model.brand or "",
		description=html_to_text(model.web_long_description or model.description or "", 5000),
		images=images,
		category=category_path(model.item_group),
		properties=specifications(model),
		varies_by=varies_by,
		variants=variants,
		rating=rating_facts(model_context),
		reviews=review_facts(model_context),
		videos=video_facts(model),
	)


def variant_offer(row, url: str, condition: str) -> frappe._dict | None:
	"""A variant's offer as the selector's footer prints it once the variant is chosen: its price,
	struck through above the list price a rule lowered. None when the page shows no price."""
	price = row.price
	if not price or flt(price.price) <= 0:
		return None
	offer = frappe._dict(
		url=url,
		price=flt(price.price, 2),
		currency=price.currency or "",
		availability=row.availability,
		condition=condition,
		struck_price=None,
		valid_from=None,
		valid_until=None,
	)
	struck = flt(price.mrp)
	if struck > offer.price:
		offer.struck_price = flt(struck, 2)
		offer.valid_from = _schema_datetime(price.valid_from)
		until = _schema_datetime(price.valid_upto)
		# a date gone by makes Google drop the listing: only a sale still running has an end
		if until and getdate(price.valid_upto) >= getdate(now_datetime()):
			offer.valid_until = until
	return offer


def rating_facts(context) -> frappe._dict | None:
	"""The average the reviews block prints (on 5) and the number of reviews, when it prints one."""
	settings = context.shopping_cart.cart_settings
	total = cint(context.get("total_reviews"))
	if not settings.get("enable_reviews") or total <= 0:
		return None
	average = flt(context.get("average_rating"), 1)
	if average <= 0:
		return None
	return frappe._dict(value=average, count=total)


def review_facts(context) -> list[frappe._dict]:
	"""The reviews the page shows: author, rating on 5, date, title and text."""
	settings = context.shopping_cart.cart_settings
	if not settings.get("enable_reviews"):
		return []
	reviews = []
	for review in (context.get("reviews") or [])[:MAX_REVIEWS]:
		rating = flt(review.get("rating"))
		# the Rating field stores 0..1; the page prints it on 5 (macros.html)
		rating = rating * 5 if rating <= 1 else rating
		author = (review.get("customer") or "").strip()
		if not author or rating <= 0:
			continue
		company = frappe.get_cached_value("Customer", author, "customer_type") == "Company"
		reviews.append(
			frappe._dict(
				author=author,
				author_type="Organization" if company else "Person",
				rating=round(rating),
				date=str(getdate(review.get("creation"))) if review.get("creation") else "",
				title=(review.get("review_title") or "").strip(),
				text=html_to_text(review.get("comment") or "", 1000),
			)
		)
	return reviews


def video_facts(doc) -> list[frappe._dict]:
	"""The videos of the gallery that Google can describe: it requires a name, a thumbnail and
	an upload date, and a way to play them (a file, or the platform's player)."""
	from webshop.webshop.utils.videos import video_info

	videos = []
	for row in doc.get("videos") or []:
		info = video_info(row.as_dict() if hasattr(row, "as_dict") else row)
		if not info or not info.poster:
			continue
		video = frappe._dict(
			name=info.title or doc.web_item_name,
			thumbnail=absolute_url(info.poster),
			uploaded=str(getdate(row.get("creation"))) if row.get("creation") else "",
		)
		if not video.uploaded:
			continue
		if info.kind == "file":
			video.content_url = absolute_url(info.src)
		else:
			video.embed_url = info.embed.split("?")[0]
		videos.append(video)
	return videos


def absolute_url(path: str) -> str:
	"""A file of this site as an address on the domain being browsed, spaces and accents
	escaped (a file name as uploaded is not a URL)."""
	from urllib.parse import quote

	from webshop.webshop.multi_site import site_url

	if path.startswith(("http://", "https://")):
		return path
	return site_url(quote(path, safe="/%?=&:+~"))


def _schema_datetime(value) -> str | None:
	"""A Pricing Rule's date as ISO 8601 with the site's time zone, as Google asks of a sale."""
	if not value:
		return None
	try:
		moment = datetime.fromisoformat(str(value))
	except ValueError:
		return None
	from zoneinfo import ZoneInfo

	from frappe.utils import get_system_timezone

	return moment.replace(tzinfo=ZoneInfo(get_system_timezone())).isoformat()
