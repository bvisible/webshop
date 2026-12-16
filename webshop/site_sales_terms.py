# //// Neoffice — added file (no upstream equivalent): the shop's sales terms, for the pages of the site.
import frappe


def sales_terms() -> dict:
    """The record the checkout makes a buyer accept, and the shop's own page of it (templates/pages/cgv)."""
    return {
        "name": frappe.db.get_single_value("Webshop Settings", "checkout_cgv"),
        "address": "/terms-and-conditions",
    }
