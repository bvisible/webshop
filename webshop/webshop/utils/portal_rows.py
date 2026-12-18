# //// Neoffice — added file (no upstream equivalent). What the card of a document says of its lines (18.12.2026).
"""The card of a quote, an order or an invoice in the customer's lists says what the document is by its first two items
and how many more it has.

ERPNext's row printed `items_preview`, the name of every line joined by commas: a 200-line invoice was a column of names
taller than the screen. The portal's list hands the template only that string (`PORTAL_ROW_DISPLAY_KEYS`), and a name may hold
a comma, so the lines are read again here, one document at a time, for the twenty a page shows."""

import frappe

SHOWN = 2


def summarise(names, shown=SHOWN):
	"""The first `shown` distinct names, in the order of the lines, and how many distinct ones are left."""
	seen = []
	for name in names:
		if name and name not in seen:
			seen.append(name)
	return {"names": seen[:shown], "more": max(len(seen) - shown, 0)}


def row_lines(doctype, name):
	"""The summary of a document's lines, for templates/includes/transaction_row.html.

	A template method, so it must not hand a document's lines to whoever writes a Web Page: it answers for the rows
	the session's own permission lets it read (the rule of the document's page, order.py), and for nothing else."""
	try:
		doc = frappe.get_doc(doctype, name)
		if not (doc.has_permission("read") or frappe.has_website_permission(doc)):
			return summarise([])
	except (frappe.DoesNotExistError, frappe.PermissionError):
		return summarise([])
	return summarise(line.get("item_name") for line in doc.get("items") or [])
