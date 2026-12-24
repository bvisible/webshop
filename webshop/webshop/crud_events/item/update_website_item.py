# //// Neoffice — moved to Commera on 2026-12-24 (commera/webshop_catalog/item_sync.py): one copy, there. Upstream's
# //// function, rewritten since (one save for all the fields, the second-hand fields, the authority of the item), is
# //// gone from here; this path stays for the hook of hooks.py. To remove with the webshop.
# //// Imported when an item is saved, not with this file: without the app on the bench the item must still be saved.
from webshop.webshop.without_commera import skip


def execute(doc, method=None):
	"""The Website Item follows its Item."""
	try:
		from commera.webshop_catalog.item_sync import follow_item
	except ModuleNotFoundError as error:
		return skip(error, "the page of an item follows the item", doc)
	follow_item(doc, method)
