# //// Neoffice — added file (no upstream equivalent). Test fixtures resolved from the
# //// site instead of assumed: upstream's tests name "Products", "Standard Selling",
# //// "All Customer Groups", none of which exist on a site installed in French, so
# //// every one of them errored before its first assertion (0971ecdb0a, 2026-08-29
# //// "réparer la suite Python et trois défauts qu'elle cachait").
# Copyright (c) 2026, bVisible and contributors
# License: GNU General Public License v3. See license.txt

"""Fixtures resolved from the site instead of assumed.

The upstream tests name their fixtures in English — "Products", "Standard
Selling", "All Customer Groups" — and ERPNext's own `make_item` defaults to the
"Products" item group. None of those exist on a site installed in French, so
every one of those tests errored on a LinkValidationError before reaching its
first assertion. Whether a test passes should not depend on the language the
shop was installed in.

Ask the site what it actually has, and create a fixture only when it has none.
"""

import frappe
from frappe.model import no_value_fields

PREFIX = "_WSTEST"


def default_company():
	return frappe.db.get_single_value("Global Defaults", "default_company")


def leaf_item_group():
	"""An item group that can hold items.

	Some sites forbid items in the root group, so never return the root.
	"""
	# //// Neoffice — was `get_value(..., {"is_group": 0})`: the first row the database hands back, which is not the same one from one
	# //// day to the next. A group that carries default rows hands them to every item made in it, and ERPNext refuses two defaults
	# //// for one company: on a copy of production data (duplicate rows since 2023) the suite failed in setUpClass whenever the
	# //// database picked such a group. Ordered, and a group with no default row first.
	groups = frappe.get_all("Item Group", filters={"is_group": 0}, pluck="name", order_by="name asc", limit_page_length=0)
	with_defaults = set(frappe.get_all("Item Default", filters={"parenttype": "Item Group"}, pluck="parent", limit_page_length=0))
	group = next((name for name in groups if name not in with_defaults), None) or (groups[0] if groups else None)
	if group:
		return group

	nom = f"{PREFIX} Group"
	if not frappe.db.exists("Item Group", nom):
		frappe.get_doc(
			{
				"doctype": "Item Group",
				"item_group_name": nom,
				"parent_item_group": root_item_group(),
			}
		).insert(ignore_permissions=True)
	return nom


def root_item_group():
	return frappe.db.get_value("Item Group", {"lft": 1}, "name")


def root_customer_group():
	"""The tree root, by nested-set position rather than by a null parent.

	`{"parent_customer_group": ("in", (None, ""))}` renders as `IN (NULL, '')`,
	and `x IN (NULL)` is NULL — never true — so such a filter silently returns
	nothing, and whatever is compared against the result is compared to null.
	"""
	return frappe.db.get_value("Customer Group", {"lft": 1}, "name") or frappe.db.get_single_value(
		"Webshop Settings", "default_customer_group"
	)


def leaf_customer_group():
	"""A customer group a Customer may belong to: never the tree root.

	A fresh site refuses "All Customer Groups" on a Customer ("Cannot select a
	Group type Customer Group"); an older site may let it through, which is
	how the root passed on osiris and failed in CI.
	"""
	return (
		frappe.db.get_single_value("Webshop Settings", "default_customer_group")
		or frappe.db.get_value("Customer Group", {"is_group": 0}, "name")
	)


def selling_price_list():
	"""The list the shop sells at, whatever it is called here."""
	nom = frappe.db.get_single_value("Webshop Settings", "price_list")
	if nom and frappe.db.exists("Price List", nom):
		return nom
	any_list = {"selling": 1, "enabled": 1}
	# The one in the company's own currency first: ERPNext 16's test records hold lists in other currencies too, and
	# a price read through an exchange rate says nothing about the shop.
	currency = frappe.get_cached_value("Company", default_company(), "default_currency") if default_company() else None
	return frappe.db.get_value("Price List", {**any_list, "currency": currency}, "name") or frappe.db.get_value(
		"Price List", any_list, "name"
	)


def snapshot_webshop_settings(champs):
	"""Current value of each named Webshop Settings field.

	Webshop Settings is a Single: a test that writes to it and relies on
	`frappe.db.rollback()` leaves the change in place once anything in the run
	commits — the shop keeps whatever the last test set. Snapshot before, restore
	in a cleanup.
	"""
	return {champ: frappe.db.get_single_value("Webshop Settings", champ) for champ in champs}


def restore_webshop_settings(valeurs):
	for champ, valeur in valeurs.items():
		frappe.db.set_single_value("Webshop Settings", champ, valeur)
	frappe.db.commit()
	frappe.local.shopping_cart_settings = None
	frappe.clear_cache()


def keep_webshop_settings(cls):
	"""Webshop Settings comes back as it was when this test class ends; called first in its setUpClass.

	For the suites that sell in ERPNext's own test company. Their rollback is not enough: the shop commits (get_party, for
	the owner of an address), and `_Test Company` with its rupee price list stayed for every suite that ran after them.
	On Frappe 16, which runs the modules in another order, eleven tests then read prices through an exchange rate or a
	receivable account of the wrong company.
	"""
	fields = [f.fieldname for f in frappe.get_meta("Webshop Settings").fields if f.fieldtype not in (*no_value_fields, "Password")]
	cls.addClassCleanup(restore_webshop_settings, snapshot_webshop_settings(fields))


def make_test_item(item_code, **properties):
	"""ERPNext's make_item, with an item group this site will accept."""
	from erpnext.stock.doctype.item.test_item import make_item

	properties.setdefault("item_group", leaf_item_group())
	return make_item(item_code, properties=properties)


def portal_customer(email, customer_name):
	"""A Customer reachable from a Website User, the way the shop sees one.

	Created muted (a welcome mail needs SMTP) and never deleted here: the
	caller decides, because a customer with orders cannot be dropped.
	"""
	if not frappe.db.exists("Customer", customer_name):
		frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": customer_name,
				"customer_group": leaf_customer_group(),
				"territory": frappe.db.get_value("Territory", {"lft": 1}, "name"),
				"email_id": email,
				# Mandatory on the fleet stack (a Property Setter makes it so),
				# harmless on stock ERPNext.
				"default_currency": frappe.db.get_single_value("Global Defaults", "default_currency")
				or frappe.db.get_value("Company", {}, "default_currency"),
			}
		).insert(ignore_permissions=True)
	if not frappe.db.exists("User", email):
		muted = frappe.flags.mute_emails
		frappe.flags.mute_emails = True
		try:
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": customer_name,
					"user_type": "Website User",
					"send_welcome_email": 0,
				}
			).insert(ignore_permissions=True)
		finally:
			frappe.flags.mute_emails = muted
	if not frappe.db.exists("Contact", {"email_id": email}):
		frappe.get_doc(
			{
				"doctype": "Contact",
				"first_name": customer_name,
				"email_ids": [{"email_id": email, "is_primary": 1}],
				"links": [{"link_doctype": "Customer", "link_name": customer_name}],
			}
		).insert(ignore_permissions=True)
	# the Portal User row is what the cart's get_party() trusts first; the
	# Contact link alone was not enough on a fresh site
	if not frappe.db.exists("Portal User", {"parent": customer_name, "user": email}):
		customer = frappe.get_doc("Customer", customer_name)
		customer.append("portal_users", {"user": email})
		customer.flags.ignore_permissions = True
		customer.flags.ignore_mandatory = True
		customer.save()
	return customer_name


# //// Neoffice — moved here from assistant/test_assistant.py: the quick order's tests
# //// (quick_order/test_quick_order.py) need the same fresh-site setup.
def ensure_shop_settings():
	"""A fresh site (CI) has no price list and hides prices; osiris has both.

	Only what is missing is written — a Single survives the rollback, and on a
	shared site a write to `tabSingles` waits on other suites' locks. What was
	written is returned so tearDownClass can put it back.
	"""
	wanted = {"enabled": 1, "show_price": 1, "price_list": selling_price_list(), "company": default_company()}
	written = {}
	for field, value in wanted.items():
		current = frappe.db.get_single_value("Webshop Settings", field)
		if not current:
			written[field] = current
			frappe.db.set_single_value("Webshop Settings", field, value)
	if written:
		frappe.db.commit()
		frappe.local.shopping_cart_settings = None
		frappe.clear_cache()
	return written
