# //// Neoffice — added file (no upstream equivalent): the site shows the sales terms the checkout asks to accept.
import frappe
from frappe.tests.utils import FrappeTestCase

from webshop.site_sales_terms import sales_terms

TERMS = "_Test Webshop Sales Terms"


class TestSiteSalesTerms(FrappeTestCase):
    def test_the_site_is_told_the_terms_of_the_checkout_and_the_shops_page_of_them(
        self,
    ):
        if not frappe.db.exists("Terms and Conditions", TERMS):
            frappe.get_doc(
                {
                    "doctype": "Terms and Conditions",
                    "title": TERMS,
                    "terms": "<p>Essai</p>",
                    "selling": 1,
                }
            ).insert(ignore_permissions=True)
        frappe.db.set_single_value("Webshop Settings", "checkout_cgv", TERMS)

        self.assertEqual(sales_terms(), {"name": TERMS, "address": "/terms-and-conditions"})
        self.assertIn(
            "webshop.site_sales_terms.sales_terms", frappe.get_hooks("site_sales_terms")
        )
