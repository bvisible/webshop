# //// Neoffice — added file (no upstream equivalent)
"""Commera holds the types of the shop since 2026-12-24 (Website Item, Webshop Settings and their tables). Frappe deletes,
at the end of a migrate, every type whose definition it finds in no installed app: on a site without Commera, the types
would go and their rows stay behind, read by nothing. So a migrate does not start there."""

import os

import frappe

MODULE = "Commera Catalogue"
TYPES = (
	"Website Item",
	"Website Item Warehouse Source",
	"Website Item Tabbed Section",
	"Website Item Video",
	"Recommended Items",
	"Website Offer",
	"Webshop Settings",
	"Webshop Warehouse Source",
	"Gift Card Amount",
	"Webshop Payment Method",
	"Webshop Trust Item",
	"Store Closure",
	"Store Opening Hours",
	"B2B Customer Group",
	"Reseller Catalogue Group",
)


class CommeraIsMissing(Exception):
	pass


def get_missing_types() -> list[str]:
	"""Those no app would bring: Commera is not on the site, or it is an earlier Commera, which does not hold them."""
	if "commera" not in frappe.get_installed_apps():
		return list(TYPES)
	folder = frappe.get_app_path("commera", frappe.scrub(MODULE), "doctype")
	return [
		name
		for name in TYPES
		if not os.path.exists(os.path.join(folder, frappe.scrub(name), f"{frappe.scrub(name)}.json"))
	]


def check():
	"""Before anything of the migrate: refuse without Commera, else hand it the types, so that a patch loads them."""
	if missing := get_missing_types():
		raise CommeraIsMissing(
			f"The definitions of {', '.join(missing)} are in the app Commera, and this site does not find them there. "
			"Nothing was changed. Bring the app up to date on the bench, then: "
			f"bench --site {frappe.local.site} install-app commera"
		)
	types = frappe.qb.DocType("DocType")
	frappe.qb.update(types).set(types.module, MODULE).where(
		types.name.isin(TYPES) & (types.module != MODULE)
	).run()
	frappe.clear_cache()
