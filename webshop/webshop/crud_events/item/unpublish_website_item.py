# //// Neoffice — added file (no upstream equivalent). An Item deleted by force (a script, a bulk delete) skips the
# //// link check that refuses to delete an Item its Website Item still names, and its product page stayed published:
# //// listed on /all-products, and answering 500 to whoever clicked it (neoffice-maintenance#2670). The page now says
# //// 404 (WebsiteItem.get_context); this takes the card out of the listings at the moment the Item goes. The
# //// unpublishing lives in Commera since 2026-12-24; the listings' caches are this app's.
from webshop.webshop.doctype.override_doctype.item_group import invalidate_cache_for
from webshop.webshop.without_commera import skip


def execute(doc, method=None):
	"""Unpublish the Website Items of a deleted Item, and refresh the listings that showed them."""
	try:
		from commera.webshop_catalog.item_sync import take_deleted_item_off_sale
	except ModuleNotFoundError as error:
		return skip(error, "the page of a deleted item goes off sale", doc)
	for row in take_deleted_item_off_sale(doc):
		if row.item_group:
			invalidate_cache_for(row, row.item_group)
