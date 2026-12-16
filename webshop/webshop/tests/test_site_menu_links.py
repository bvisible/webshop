# //// Neoffice — added file (no upstream equivalent): the shop's kinds of link for the site's menus.
"""A menu entry pointing at a category, a product or a brand leads there, and goes when the target is not shown."""

import frappe
from frappe.tests.utils import FrappeTestCase

from webshop import site_menu_links as links
from webshop.site_menu_links import (
    brand_addresses,
    category_addresses,
    kinds,
    product_addresses,
)
from webshop.webshop.doctype.website_item.test_website_item import (
    create_regular_web_item,
)

GROUP = "Essai menu category"
ABOVE = "Essai menu aisle"
UNDER = "Essai menu shelf"
BRAND = "Essai menu brand"
PRODUCT = "Essai menu product"


class TestSiteMenuLinks(FrappeTestCase):
    def test_the_shop_declares_its_kinds(self):
        self.assertIn(
            "webshop.site_menu_links.kinds", frappe.get_hooks("site_menu_link_types")
        )
        self.assertEqual(set(kinds()), {"category", "product", "brand"})

    def test_a_category_leads_to_its_page_while_it_is_shown(self):
        if not frappe.db.exists("Item Group", GROUP):
            parent = (
                frappe.db.get_value(
                    "Item Group", {"is_group": 1, "parent_item_group": ""}
                )
                or None
            )
            frappe.get_doc(
                {
                    "doctype": "Item Group",
                    "item_group_name": GROUP,
                    "parent_item_group": parent,
                    "show_in_website": 1,
                }
            ).insert(ignore_permissions=True)
        frappe.db.set_value(
            "Item Group", GROUP, {"show_in_website": 1, "route": "essai-menu-category"}
        )

        self.assertEqual(category_addresses([GROUP]), {GROUP: "/essai-menu-category"})

        frappe.db.set_value("Item Group", GROUP, "show_in_website", 0)
        self.assertEqual(category_addresses([GROUP]), {})

    def test_a_subcategory_is_offered_under_the_name_of_its_parent(self):
        root = frappe.db.get_value(
            "Item Group", {"is_group": 1, "parent_item_group": ""}
        )
        for name, parent in ((ABOVE, root), (UNDER, ABOVE)):
            if not frappe.db.exists("Item Group", name):
                frappe.get_doc(
                    {
                        "doctype": "Item Group",
                        "item_group_name": name,
                        "parent_item_group": parent or None,
                        "is_group": name == ABOVE,
                        "show_in_website": 1,
                    }
                ).insert(ignore_permissions=True)
            frappe.db.set_value("Item Group", name, "show_in_website", 1)

        self.assertIn(
            {"value": UNDER, "label": f"{ABOVE} › {UNDER}"},
            links.search_categories(UNDER),
        )
        # the root of all categories says nothing about the one under it
        self.assertIn({"value": ABOVE, "label": ABOVE}, links.search_categories(ABOVE))

    def test_a_brand_without_a_page_leads_to_the_catalogue_filtered_on_it(self):
        if not frappe.db.exists("Brand", BRAND):
            frappe.get_doc({"doctype": "Brand", "brand": BRAND}).insert(
                ignore_permissions=True
            )

        address = brand_addresses([BRAND, "No such brand"])

        self.assertEqual(list(address), [BRAND])
        self.assertTrue(address[BRAND].startswith("/"))

    def test_a_product_that_does_not_exist_leads_nowhere(self):
        self.assertEqual(product_addresses(["no-such-product"]), {})

    def test_the_editor_finds_and_names_a_category_that_is_shown(self):
        self.test_a_category_leads_to_its_page_while_it_is_shown()
        frappe.db.set_value("Item Group", GROUP, "show_in_website", 1)

        self.assertIn(
            {"value": GROUP, "label": GROUP}, links.search_categories("Essai menu cat")
        )
        self.assertEqual(links.category_names([GROUP]), {GROUP: GROUP})

        frappe.db.set_value("Item Group", GROUP, "show_in_website", 0)
        self.assertNotIn(
            GROUP, [row["value"] for row in links.search_categories("Essai menu cat")]
        )

    def test_the_editor_finds_and_names_a_brand(self):
        if not frappe.db.exists("Brand", BRAND):
            frappe.get_doc({"doctype": "Brand", "brand": BRAND}).insert(
                ignore_permissions=True
            )

        self.assertIn(
            {"value": BRAND, "label": BRAND}, links.search_brands("Essai menu bra")
        )
        self.assertEqual(links.brand_names([BRAND, "No such brand"]), {BRAND: BRAND})

    def test_the_editor_offers_published_products_only(self):
        self.test_a_category_leads_to_its_page_while_it_is_shown()  # a group this site has, whatever its language
        product = create_regular_web_item(PRODUCT, item_args={"item_group": GROUP}).name
        frappe.db.set_value(
            "Website Item", product, {"published": 1, "web_item_name": PRODUCT}
        )

        self.assertIn(
            {"value": product, "label": PRODUCT},
            links.search_products("Essai menu prod"),
        )
        self.assertEqual(links.product_names([product]), {product: PRODUCT})

        frappe.db.set_value("Website Item", product, "published", 0)
        self.assertNotIn(
            product, [row["value"] for row in links.search_products("Essai menu prod")]
        )

    # //// Neoffice — each kind says what it holds, so that a rename in the ERP is followed (builder.site_menu)
    def test_a_renamed_brand_keeps_its_entry(self):
        if not frappe.db.exists("DocType", "Site Menu"):
            self.skipTest("the Builder installed here has no site menus")
        brand = f"{BRAND} {frappe.generate_hash(length=6)}"
        frappe.get_doc({"doctype": "Brand", "brand": brand}).insert(ignore_permissions=True)
        menu = {"doctype": "Site Menu", "title": f"{brand} menu"}
        top = frappe.get_doc(menu).insert(ignore_permissions=True).name
        entry = frappe.get_doc(
            {**menu, "parent_site_menu": top, "link_type": "brand", "link_value": brand}
        ).insert(ignore_permissions=True)

        frappe.rename_doc("Brand", brand, f"{brand} renamed", force=True)

        self.assertEqual(
            frappe.db.get_value("Site Menu", entry.name, "link_value"),
            f"{brand} renamed",
        )
