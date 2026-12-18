# //// Neoffice — added file (no upstream equivalent). What the card of a document says of its lines (18.12.2026).
"""The card of a quote, an order or an invoice in the customer's lists says what the document is by its first two items
and how many more it has.

ERPNext's row printed `items_preview`, the name of every line joined by commas: a 200-line invoice was a column of names
taller than the screen. The portal's list hands the template only that string (`PORTAL_ROW_DISPLAY_KEYS`), and a name may hold
a comma, so the lines are read again here, one document at a time, for the twenty a page shows."""

import html as html_lib
import re

import frappe
from frappe.utils import getdate, nowdate

SHOWN = 2


def summarise(names, shown=SHOWN):
	"""The first `shown` distinct names, in the order of the lines, and how many distinct ones are left."""
	seen = []
	for name in names:
		if name and name not in seen:
			seen.append(name)
	return {"names": seen[:shown], "more": max(len(seen) - shown, 0)}


def plain_text(html):
	"""A description as the words it says: no tag, no mark, one space between words.

	An item's description is rich text; html2text turned it into markdown, and a customer read « **massif** »,
	« [fiche](…) » and « * un * deux » on the sheet (18.12.2026). Scripts and styles go with their content."""
	text = re.sub(r"(?is)<(script|style)\b.*?</\1\s*>", " ", html or "")
	text = re.sub(r"(?i)<\s*(br|/p|/div|/li|/tr|/td|/h[1-6])\b[^>]*>", " ", text)
	text = re.sub(r"</?[a-zA-Z][^>]*>", "", text)
	return " ".join(html_lib.unescape(text).split())


STATUS_COLORS = {
	"Paid": "green",
	"Completed": "green",
	"Ordered": "green",
	"Unpaid": "orange",
	"Partly Paid": "orange",
	"Unpaid and Discounted": "orange",
	"Partly Paid and Discounted": "orange",
	"On Hold": "orange",
	"To Deliver and Bill": "orange",
	"To Bill": "orange",
	"To Deliver": "orange",
	"Partially Ordered": "orange",
	"Overdue": "red",
	"Overdue and Discounted": "red",
	"Cancelled": "red",
	"Lost": "red",
	"Closed": "gray",
	"Expired": "gray",
	"Credit Note Issued": "gray",
	"Return": "gray",
	"Draft": "gray",
}


def portal_status(doc):
	"""What a document's state is called and how it is coloured, the same on its card and on its sheet.

	ERPNext's portal says two things: the card reads the stored `status` (« Partly Paid », but an expired quotation is
	still « Open » until a nightly job moves it) and the sheet reads `set_indicator()` (« Unpaid » for a partly paid or a
	cancelled invoice, « Expired » for the quotation). The customer read two states for one document. One rule: a
	cancelled document is cancelled, a quotation past its date is expired, otherwise the stored status; the colour is
	the status's, else the one the document carries."""
	status = doc.get("status")
	if doc.get("docstatus") == 2:
		status = "Cancelled"
	elif (
		doc.get("doctype") == "Quotation"
		and doc.get("docstatus") == 1
		and status in (None, "", "Open")
		and doc.get("valid_till")
		and getdate(doc.get("valid_till")) < getdate(nowdate())
	):
		status = "Expired"
	if not status:
		return {"title": None, "color": doc.get("indicator_color")}
	return {"title": status, "color": STATUS_COLORS.get(status) or doc.get("indicator_color") or "blue"}


def row_lines(doctype, name):
	"""The summary of a document's lines, for templates/includes/transaction_row.html.

	A template method, so it must not hand a document's lines to whoever writes a Web Page: it answers for the rows
	the session's own permission lets it read (the rule of the document's page, order.py), and for nothing else."""
	try:
		doc = frappe.get_doc(doctype, name)
		if not (doc.has_permission("read") or frappe.has_website_permission(doc)):
			return {**summarise([]), "status": None, "date": None}
	except (frappe.DoesNotExistError, frappe.PermissionError):
		return {**summarise([]), "status": None, "date": None}
	# the card says the document's state as its sheet does (portal_status)
	return {
		**summarise(line.get("item_name") for line in doc.get("items") or []),
		"status": portal_status(doc),
		# the date the sheet says (the list row only carries the day the document was last touched)
		"date": doc.get("transaction_date") or doc.get("posting_date"),
	}
