# //// Neoffice — moved to Commera on 2026-12-24 (commera/webshop_catalog/item_sync.py): one copy, there. Upstream's
# //// function, rewritten since (one save for all the fields, the second-hand fields, the authority of the item), is
# //// gone from here; this path stays for the hook of hooks.py. To remove with the webshop.
from commera.webshop_catalog.item_sync import follow_item as execute  # noqa: F401
