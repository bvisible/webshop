# //// Neoffice — added file (no upstream equivalent): what an entry of a site menu (the builder's Site Menu) can point
# //// at on a site with this shop: a category, a product, a brand. Declared through the site_menu_link_types hook.
"""The shop's kinds of link for the site's menus, and the addresses they lead to."""

import frappe
from frappe import _

from webshop.webshop.product_data_engine.brand_pages import (
    brand_link,
    brand_page_routes,
)
from webshop.webshop.utils import spellings


def kinds() -> dict:
    return {
        "category": {
            "label": _("Category"),
            "resolve": category_addresses,
            "names": category_names,
            "search": search_categories,
            "doctype": "Item Group",
        },
        "product": {
            "label": _("Product"),
            "resolve": product_addresses,
            "names": product_names,
            "search": search_products,
            "doctype": "Website Item",
        },
        "brand": {
            "label": _("Brand"),
            "resolve": brand_addresses,
            "names": brand_names,
            "search": search_brands,
            "doctype": "Brand",
        },
    }


def category_addresses(values: list) -> dict:
    groups = frappe.get_all(
        "Item Group",
        filters={"name": ("in", values), "show_in_website": 1},
        fields=["name", "route"],
    )
    return {
        group.name: "/" + group.route.lstrip("/") for group in groups if group.route
    }


def product_addresses(values: list) -> dict:
    products = frappe.get_all(
        "Website Item",
        filters={"name": ("in", values), "published": 1},
        fields=["name", "route"],
    )
    return {
        product.name: "/" + product.route.lstrip("/")
        for product in products
        if product.route
    }


def brand_addresses(values: list) -> dict:
    routes = brand_page_routes()
    found = frappe.get_all("Brand", filters={"name": ("in", values)}, pluck="name")
    return {brand: "/" + brand_link(brand, routes) for brand in found}


def category_names(values: list) -> dict:
    groups = frappe.get_all(
        "Item Group",
        filters={"name": ("in", values)},
        fields=["name", "item_group_name"],
    )
    return {group.name: group.item_group_name for group in groups}


def product_names(values: list) -> dict:
    products = frappe.get_all(
        "Website Item",
        filters={"name": ("in", values)},
        fields=["name", "web_item_name"],
    )
    return {product.name: product.web_item_name for product in products}


def brand_names(values: list) -> dict:
    return {
        brand: brand
        for brand in frappe.get_all(
            "Brand", filters={"name": ("in", values)}, pluck="name"
        )
    }


# the catalogue is the instance's: every site with a shop offers the same, so the site asked for changes nothing
def search_categories(text: str, website_profile: str | None = None) -> list:
    groups = frappe.get_all(
        "Item Group",
        filters={"show_in_website": 1},
        or_filters=spellings.anywhere("Item Group", text, ("item_group_name",)),
        fields=["name", "item_group_name", "parent_item_group"],
        order_by="item_group_name",
        limit=8,
    )
    # two subcategories may bear the same name: each is offered with the category above it, the root left out
    parents = [group.parent_item_group for group in groups if group.parent_item_group]
    above = {
        row.name: row.item_group_name
        for row in frappe.get_all(
            "Item Group",
            filters={"name": ("in", parents), "parent_item_group": ("is", "set")},
            fields=["name", "item_group_name"],
        )
    }
    found = []
    for group in groups:
        label = group.item_group_name
        if group.parent_item_group in above:
            label = f"{above[group.parent_item_group]} › {label}"
        found.append({"value": group.name, "label": label})
    return found


def search_products(text: str, website_profile: str | None = None) -> list:
    products = frappe.get_all(
        "Website Item",
        filters={"published": 1},
        or_filters=spellings.anywhere(
            "Website Item", text, ("web_item_name", "item_code")
        ),
        fields=["name", "web_item_name"],
        order_by="web_item_name",
        limit=8,
    )
    return [
        {"value": product.name, "label": product.web_item_name} for product in products
    ]


def search_brands(text: str, website_profile: str | None = None) -> list:
    brands = frappe.get_all(
        "Brand",
        or_filters=spellings.anywhere("Brand", text, ("name",)),
        pluck="name",
        order_by="name",
        limit=8,
    )
    return [{"value": brand, "label": brand} for brand in brands]
