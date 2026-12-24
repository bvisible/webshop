# Copyright (c) 2015, Frappe Technologies Pvt. Ltd. and Contributors
# License: GNU General Public License v3. See license.txt

# //// Neoffice — 24.12.2026: an instance draws the theme's copy (neoffice_theme/templates/pages/order.py), which comes after this app; this one
# //// is left for a bench without the theme, such as this app's CI. A change goes there.

import frappe
from frappe import _

# //// Neoffice — see make_payment_request.
from frappe.utils import cint

from webshop.webshop.doctype.webshop_settings.webshop_settings import show_attachments

# //// Neoffice — see get_context.
from webshop.webshop.shopping_cart import pending_order

# //// Neoffice — see get_context (the words of a description, the state of a document).
from webshop.webshop.utils.portal_rows import plain_text, portal_status


# //// Neoffice — added function (no upstream equivalent). The page offered "Pay" whatever the state of the
# //// document, and make_payment_request raised the request: a customer could pay an order the shop had
# //// cancelled or closed. An order On Hold stays payable: it waits for that very payment. order.html
# //// states the same rule on its button.
def can_be_paid(doc):
	return (
		doc.doctype in ("Sales Order", "Sales Invoice")
		and doc.docstatus == 1
		and doc.get("status") not in ("Cancelled", "Closed")
	)


# //// Neoffice — added function (no upstream equivalent): what the Pay button of the sheet charges, said once for the button and
# //// for the rule that shows it (18.12.2026). An invoice asks what is left to pay; an order, its rounded total less the advance
# //// already paid (erpnext's get_amount), not the grand total this button used to print (11.22 under a button that charged 11.20).
def amount_to_pay(doc):
	if doc.doctype == "Sales Invoice":
		return doc.get("outstanding_amount") or 0
	return (doc.get("rounded_total") or doc.get("grand_total") or 0) - (doc.get("advance_paid") or 0)


def get_context(context):
	context.body_class = "product-page"  # //// Neoffice — the shop's ground (webshop_ground.scss)
	context.no_cache = 1
	context.show_sidebar = True
	context.doc = frappe.get_doc(frappe.form_dict.doctype, frappe.form_dict.name)
	# //// Neoffice — multilingual lot 5: the lines are named in the language of the page, else of the order
	from webshop.webshop.utils.localized import localize_lines

	localize_lines(context.doc)
	# //// Neoffice — a description as the words it says, not as markdown (portal_rows.plain_text).
	for line in context.doc.get("items") or []:
		line.plain_description = plain_text(line.get("display_description") or line.get("description"))
	# //// Neoffice — the placeholder order a card payment is raised on (pending_order.py) is no order yet: it has no
	# //// page, whoever asks (its "Pay" button would raise a second payment on the cart's behalf). Judged on the name
	# //// of the document LOADED: the database finds `pending-qtn-1` or an accented spelling as it finds the real name.
	if context.doc.doctype == "Sales Order" and pending_order.is_placeholder(context.doc.name):
		raise frappe.DoesNotExistError
	if hasattr(context.doc, "set_indicator"):
		context.doc.set_indicator()
	# //// Neoffice — the state the card of the list says (portal_rows.portal_status): the sheet read set_indicator() alone and said
	# //// « Unpaid » of a cancelled or a partly paid invoice, and the card said « Cancelled » or « Partly Paid ».
	context.status = portal_status(context.doc)

	if show_attachments():
		context.attachments = get_attachments(frappe.form_dict.doctype, frappe.form_dict.name)

	context.parents = frappe.form_dict.parents
	context.title = frappe.form_dict.name
	context.payment_ref = frappe.db.get_value(
		"Payment Request", {"reference_name": frappe.form_dict.name}, "name"
	)

	context.enabled_checkout = frappe.get_doc("Webshop Settings").enable_checkout
	# //// Neoffice — the Pay form posts it (#2222, see make_payment_request).
	from frappe.sessions import get_csrf_token

	context.csrf_token = get_csrf_token()

	default_print_format = frappe.db.get_value(
		"Property Setter",
		dict(property="default_print_format", doc_type=frappe.form_dict.doctype),
		"value",
	)
	if default_print_format:
		context.print_format = default_print_format
	else:
		context.print_format = "Standard"

	# //// Neoffice — the fallback upstream 15.124 gave its own order page (a member of the staff reads what
	# //// the desk lets them read): the new has_website_permission answers False to an account without the
	# //// Customer or Supplier role, a Website Manager included, who would meet "Not Permitted" on /order.
	if not (context.doc.has_permission("read") or frappe.has_website_permission(context.doc)):
		frappe.throw(_("Not Permitted"), frappe.PermissionError)

	# //// Neoffice — the loyalty points are no longer offered on this page (18.12.2026): they are used at the checkout and
	# //// nowhere else. Their balance and their history are in the « Loyalty points » page of the account. The block that read
	# //// the program, rounded the balance down to ten and priced it for the entry order.html showed, and get_redemption_factor
	# //// that the entry asked for, went with it.

	# //// Neoffice — the button's one rule, said once here (order.html reads it): an order or an invoice that can be paid
	# //// (can_be_paid), when the shop takes payments, and an invoice with something left to pay.
	# //// Neoffice — and something to pay: an order of 0 offered « Pay CHF 0.00 » (18.12.2026).
	context.pay_amount = amount_to_pay(context.doc)
	context.show_pay_button = bool(context.enabled_checkout and can_be_paid(context.doc) and context.pay_amount > 0)

	# //// Neoffice — the rest of the loyalty reading went too (see the note above show_pay_button).
	# show Make Purchase Invoice button based on permission
	context.show_make_pi_button = frappe.has_permission("Purchase Invoice", "create")


# //// Neoffice — added function (no upstream equivalent): the order page's "Pay" button. erpnext's make_payment_request
# //// asks its caller for the right to create a Payment Request (v15.99.0, GHSA-wpfx-jw7g-7f83), which a portal customer
# //// does not have: the button, which called it directly, would stop working. The page already shows an order only to
# //// whoever the website permission lets see it; the same test guards the request, which is then made as the system.
# //// Drop this, and the form that posts to it in order.html, if upstream's page ever makes its own way to it.
# //// Neoffice — POST only (neoffice-maintenance#2222): a GET that creates a Payment Request could be fired by any
# //// page at a signed-in customer. The order page posts a form with its CSRF token, as erpnext's does since
# //// v15.124.4 (71b17c6aff).
@frappe.whitelist(methods=["POST"])
def make_payment_request(**args):
	args = frappe._dict(args)
	if args.dt not in ("Sales Order", "Sales Invoice") or not isinstance(args.dn, str):
		frappe.throw(_("Not Permitted"), frappe.PermissionError)

	# //// Neoffice — loaded once: the placeholder test and the permission test below judge the same document.
	order = frappe.get_doc(args.dt, args.dn)

	# //// Neoffice — the cart's placeholder order is no order to pay (pending_order.py): the cart is paid through
	# //// the checkout. Judged on the name of the document loaded (see get_context).
	if order.doctype == "Sales Order" and pending_order.is_placeholder(order.name):
		frappe.throw(_("Not Permitted"), frappe.PermissionError)

	# //// Neoffice — the document loaded above (it was loaded here).
	# //// Neoffice — same fallback as in get_context (upstream 15.124's has_website_permission needs the Customer role).
	if not (order.has_permission("read") or frappe.has_website_permission(order)):
		frappe.throw(_("Not Permitted"), frappe.PermissionError)

	# //// Neoffice — see can_be_paid. After the test above: a stranger learns nothing of the order's state.
	if not can_be_paid(order):
		frappe.throw(_("This order can no longer be paid."), frappe.PermissionError)

	# //// Neoffice — what the two links of the page send, and nothing else. Every other argument went
	# //// through to erpnext, which runs below as Administrator: `party_type` and `party` read the default
	# //// bank account of any party into the answer, `recipient_id` mailed the link anywhere,
	# //// `payment_request_type` or `mode_of_payment` made another request than the page's. The party is
	# //// now the order's, no bank account is named, and the answer is the redirect to the payment page. A
	# //// document handed in by the client (`ref_doc`) goes with the rest.
	request = {"dt": order.doctype, "dn": order.name, "submit_doc": 1, "order_type": "Shopping Cart"}
	if cint(args.get("loyalty_points")):
		request["loyalty_points"] = cint(args.get("loyalty_points"))
	# the account of the shop's settings (the checkout names it); a browser picks no other one
	account = frappe.db.get_single_value("Webshop Settings", "payment_gateway_account")
	if account and args.get("payment_gateway_account") == account:
		request["payment_gateway_account"] = account

	from erpnext.accounts.doctype.payment_request.payment_request import (
		make_payment_request as erpnext_make_payment_request,
	)

	session = frappe.local.session
	previous = session.user
	# not frappe.set_user(): it replaces the session id and its data too
	session.user = "Administrator"
	try:
		# //// Neoffice — `request`, not the caller's arguments: see above.
		return erpnext_make_payment_request(**request)
	finally:
		session.user = previous


# //// Neoffice — get_redemption_factor, the call of the points' entry, went with the entry (see get_context).
def get_attachments(dt, dn):
	return frappe.get_all(
		"File",
		fields=["name", "file_name", "file_url", "is_private"],
		filters={"attached_to_name": dn, "attached_to_doctype": dt, "is_private": 0},
	)
