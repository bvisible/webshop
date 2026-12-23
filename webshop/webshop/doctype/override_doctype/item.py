import frappe
from erpnext.stock.doctype.item.item import Item
from frappe import _
from frappe.utils import get_link_to_form

# //// Neoffice — an app that keeps the shop merges the two Website Items
from webshop.webshop.crud_events.item.validate_duplicate_website_item import merge_website_items
from webshop.webshop.doctype.override_doctype.item_group import invalidate_cache_for


class DataValidationError(frappe.ValidationError):
	pass


class WebshopItem(Item):
	def on_update(self):
		super().on_update()
		invalidate_cache_for_item(self)
		super().on_update()

	def before_rename(self, old_name, new_name, merge=False):
		self.validate_duplicate_website_item_before_merge(old_name, new_name)
		return super().before_rename(old_name, new_name, merge)

	def validate_duplicate_website_item_before_merge(self, old_name, new_name):
		"""
		Block merge if both old and new items have website items against them.
		This is to avoid duplicate website items after merging.
		"""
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

	def after_rename(self, old_name, new_name, merge):
		if self.published_in_website:
			invalidate_cache_for_item(self)

		super().after_rename(old_name, new_name, merge)


def invalidate_cache_for_item(doc):
	"""Invalidate Item Group cache and rebuild ItemVariantsCacheManager."""
	invalidate_cache_for(doc, doc.item_group)

	if doc.get("old_item_group") and doc.get("old_item_group") != doc.item_group:
		invalidate_cache_for(doc, doc.old_item_group)
