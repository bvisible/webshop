import frappe
from frappe import _
from frappe.utils import get_link_to_form


class DataValidationError(frappe.ValidationError):
	pass


# //// Neoffice — two products on sale could never be merged: each has its Website Item. An app that keeps the shop (Commera)
# //// declares « merge_website_items » and merges the two itself; without one, the merge is refused as upstream.
def merge_website_items(web_items, old_name, new_name):
	"""Whether an app merged the Website Item of the item that leaves into the one of the item kept."""
	names = {d.get("item_code"): d.get("name") for d in web_items}
	takers = frappe.get_hooks("merge_website_items")
	for taker in takers:
		frappe.get_attr(taker)(names[old_name], names[new_name])
	return bool(takers)


def execute(doc, method=None, old_name=None, new_name=None, merge=False):
	"""
	Block merge if both old and new items have website items against them.
	This is to avoid duplicate website items after merging.
	"""
	if not merge:
		return

	web_items = frappe.get_all(
		"Website Item",
		filters={"item_code": ["in", [old_name, new_name]]},
		fields=["item_code", "name"],
	)

	if len(web_items) <= 1:
		return

	# //// Neoffice — see merge_website_items
	if merge_website_items(web_items, old_name, new_name):
		return

	old_web_item = next(d.get("name") for d in web_items if d.get("item_code") == old_name)
	web_item_link = get_link_to_form("Website Item", old_web_item)
	old_name, new_name = frappe.bold(old_name), frappe.bold(new_name)

	# //// Neoffice — upstream built the sentence in an f-string and then called _() on the result: the
	# //// key changed with every item name and never matched a catalogue entry, so the message stayed
	# //// English. The template is the key, the values are formatted in after the translation.
	msg = _("Please delete linked Website Item {0} before merging {1} into {2}").format(
		frappe.bold(web_item_link), old_name, new_name
	)
	frappe.throw(msg, title=_("Cannot Merge"), exc=DataValidationError)
