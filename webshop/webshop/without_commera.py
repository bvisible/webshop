# //// Neoffice — added file (no upstream equivalent). Part of this app's code lives in Commera (multi_warehouse, the page that
# //// follows its item, 2026-12-24). A bench that lacks Commera must still save an Item, submit an order, an invoice and a
# //// receipt: what runs on their events is skipped and the Error Log says so. To remove with the webshop.
import frappe

SAID_FOR = 60 * 60  # seconds: an import of a thousand items writes one line, not a thousand


def skip(error: ModuleNotFoundError, what: str, doc) -> None:
	"""Say in the Error Log that `what` was not done for `doc`: every order and invoice, the items once an hour. Any import
	error but « no Commera here » is raised."""
	if error.name != "commera":
		raise error
	if doc.doctype == "Item":
		key = f"webshop_without_commera:{what}"
		if frappe.cache.get_value(key, expires=True):
			return
		frappe.cache.set_value(key, 1, expires_in_sec=SAID_FOR)
	# Deferred: written even when the document is refused further on and its transaction rolled back.
	frappe.log_error(
		"The app Commera is missing on this bench",
		f"Not looked at: {what}. The document itself is not held back. Bring the app to the bench: {error}",
		reference_doctype=doc.doctype,
		reference_name=doc.name,
		defer_insert=True,
	)


def get_skipped_hook(error: ModuleNotFoundError, what: str):
	"""The document event to run in place of the one Commera holds."""
	if error.name != "commera":
		raise error

	def hook(doc, method=None):
		skip(error, what, doc)

	return hook
