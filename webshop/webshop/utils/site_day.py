# //// Neoffice — added file (no upstream equivalent).
"""The day of the site, for a query.

A promotion and a price carry the day of the shop: whoever writes them reads the site's clock. The database lives on the
server's, UTC on every instance: with `CURDATE()`, from midnight to one o'clock in Switzerland (two in summer), the shop
listed the discounts of the day before while the cart, which ERPNext prices on the day of the site, counted those of the day.
"""

import frappe
from frappe.utils import nowdate


def site_day() -> str:
	"""Today where the shop is, quoted: to write in a query in place of `CURDATE()`."""
	return frappe.db.escape(nowdate())
