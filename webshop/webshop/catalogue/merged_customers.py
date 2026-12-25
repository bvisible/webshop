# //// Neoffice — added file (no upstream equivalent).
"""Two customers merged into one keep one brand for their catalogues and one access to the partner API.

A customer has one of each (`customer` is unique): Frappe's merge writes the customer who stays on both, and ended in
« Duplicate entry », in a job, while the desk said « renamed ».

- The brand and the margins of the customer who stays are left as they are, and so is their access: no access grows unsaid.
- A key in use by the customer who goes refuses the merge: nobody finds it cut, or reading another customer's orders.
- Both records are read by the name of their customer: the only one of the two is renamed after the one who stays.

Nothing is deleted in before_rename: the desk runs it a first time, rolls back what it wrote and leaves the merge to a job.
"""

import frappe
from frappe import _
from frappe.model.rename_doc import rename_doc
from frappe.utils import escape_html

from webshop.webshop.catalogue.api import DOCTYPE as PROFILE
from webshop.webshop.partner_api.access import ACTIVE
from webshop.webshop.partner_api.access import DOCTYPE as ACCESS


def set_records_aside(doc, method=None, old=None, new=None, merge=False):
	"""before_rename of a Customer: refuses, or takes the records of the one who goes out of the merge's way."""
	if not merge:
		return
	names = [frappe.bold(escape_html(customer)) for customer in (old, new)]
	aside = {}
	for doctype in (ACCESS, PROFILE):
		going, kept = _record_of(doctype, old), _record_of(doctype, new)
		if not going:
			continue
		if doctype == ACCESS and _key_in_use(going):
			_refuse(names)
		if kept:
			frappe.db.set_value(doctype, going, "customer", None, update_modified=False)
			aside[doctype] = going
			frappe.msgprint(_say_what_stays(doctype).format(*names))
	# Frappe hands `_local` over to the document after_rename receives
	doc._local = frappe._dict(getattr(doc, "_local", None) or {}, shop_records_aside=aside)


def join_records(doc, method=None, old=None, new=None, merge=False):
	"""after_rename of a Customer: the history and the files of a record set aside join the one that stays."""
	aside = ((getattr(doc, "_local", None) or {}).get("shop_records_aside") if merge else None) or {}
	for doctype in (ACCESS, PROFILE):
		kept = _record_of(doctype, new)
		if going := aside.get(doctype):
			# The logo of the other brand stays attached, and is not the one the catalogues print
			attached = {"attached_to_doctype": doctype, "attached_to_name": going}
			frappe.db.set_value("File", attached, "attached_to_field", None, update_modified=False)
			_rename(doctype, going, kept, merge=True)
		if kept and kept != new and not frappe.db.exists(doctype, new):
			_rename(doctype, kept, new)


def forget_buyer(doc, method=None):
	"""after_delete of a User: an access that names a deleted account can no longer be saved, so neither suspended nor resumed."""
	if frappe.db.table_exists(ACCESS):
		frappe.db.set_value(ACCESS, {"requested_by": doc.name}, "requested_by", None, update_modified=False)


def _refuse(names):
	frappe.throw(
		_(
			"The key of {0} for the partner API is in use, and after the merge it would read the prices and the orders of {1}. Warn the person who uses it, suspend the access of {0}, then merge again."
		).format(*names),
		title=_("A partner API key is in use"),
	)


def _say_what_stays(doctype):
	if doctype == ACCESS:
		return _("{0} and {1} each had an access to the partner API: the access of {1} stays as it is.")
	return _("{0} and {1} each had a brand for their catalogues: the brand and the margins of {1} stay.")


def _key_in_use(access):
	status, key_id = frappe.db.get_value(ACCESS, access, ["status", "key_id"])
	return status == ACTIVE and bool(key_id)


def _record_of(doctype, customer):
	return frappe.db.get_value(doctype, {"customer": customer}, for_update=True)


def _rename(doctype, old, new, merge=False):
	# Whoever merges two customers has no right on these records, nor needs one
	rename_doc(
		doctype, old, new, merge=merge, ignore_permissions=True, show_alert=False, rebuild_search=False
	)
