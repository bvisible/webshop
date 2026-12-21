import frappe
from frappe import _
import json
import uuid
from frappe.utils import now_datetime, add_days, cstr, flt, get_email_address
from webshop.webshop.shopping_cart.cart import guess_territory, set_price_list_and_rate, set_taxes, _apply_shipping_rule, get_party, apply_cart_settings, decorate_quotation_doc, get_cart_quotation, _get_cart_quotation, is_gift_card_item
from webshop.webshop.doctype.webshop_settings.webshop_settings import get_shopping_cart_settings
# //// Neoffice — #277: see shop_rights.py. Upstream v15 checks Item and Account read on
# //// the SESSION user inside the quotation's validate; a visitor (Guest) reads neither.
from webshop.webshop.shopping_cart.shop_rights import save_as_shop, shop_rights

# //// Neoffice — the most lines a visitor's cart is priced for: the quick order takes 200 lines at a time,
# //// on top of what the cart holds, and the largest shop cart of an instance is far below. The list came
# //// from the request, with the body's limit of 25 MB for only bound, and each line costs some twenty
# //// queries (#2296).
MAX_CART_LINES = 500


@frappe.whitelist(allow_guest=True)
def get_guest_session_id():
    """Get or create a guest session ID"""
    guest_session_id = frappe.request.cookies.get('guest_session_id')
    
    if not guest_session_id:
        guest_session_id = str(uuid.uuid4())
        # Cookie expires in 7 days
        expires = add_days(now_datetime(), 7)
        
        # Use Frappe's method to set a cookie
        frappe.local.cookie_manager.set_cookie(
            'guest_session_id',
            guest_session_id,
            expires=expires.strftime('%a, %d-%b-%Y %H:%M:%S GMT'),
            httponly=True,
            secure=True
        )
    
    return guest_session_id

# //// Neoffice — no longer whitelisted. No page calls it: the visitor's cart goes through cart.update_cart,
# //// whose checks (a site for professionals, a shop without guest carts, the stock, the amount of a gift
# //// card) this door walked around, with the rates and warehouses of its list and a new Quotation per call
# //// (#2296).
def create_guest_quotation(items=None):
    """Create or update a quotation for a guest"""
    # //// Neoffice — the rule update_cart applies, for a caller that does not go through it: a visitor on a
    # //// site for professionals has no cart, and this one was priced at the resellers' tariff. Asking for
    # //// the cart is no filling.
    if items:
        from webshop.webshop.multi_site import require_login_to_buy

        require_login_to_buy()
    
    # If items is a JSON string, convert it to a list
    if isinstance(items, str):
        try:
            items = json.loads(items)
        except json.JSONDecodeError:
            frappe.throw(_("Invalid items format"))

    # //// Neoffice — see MAX_CART_LINES: refused before anything is priced
    if items and len(items) > MAX_CART_LINES:
        frappe.throw(_("At most {0} lines per cart.").format(MAX_CART_LINES))

    # Get the guest_session_id from the cookie
    guest_session_id = frappe.request.cookies.get('guest_session_id')
    
    if not guest_session_id:
        # //// Neoffice — `flags`: the key this very request has already given (cart._the_visitors_open_cart)
        guest_session_id = frappe.flags.webshop_guest_session_id or str(uuid.uuid4())
        frappe.flags.webshop_guest_session_id = guest_session_id

    # Check for an existing quotation for this guest_session_id
    existing_quotation = frappe.db.get_value(
        'Quotation',
        {
            'guest_session_id': guest_session_id,
            'docstatus': 0,
            'status': 'Draft'
        },
        'name'
    )

    # 🔴 Two situations the code used to conflate, and the mix-up cost a
    # visitor's cart: `items=None` means "give me my cart"
    # (most calls), whereas an EMPTY LIST means "there is
    # nothing left in it". The second case left the quotation unchanged: the
    # visitor removed their last item and found it again on reload, on a
    # draft that nothing ever deleted.
    #
    # A cart emptied of its last line is no longer a cart. It goes away,
    # just like it does for a signed-in customer.
    if existing_quotation and isinstance(items, list) and not items:
        # //// Neoffice — the placeholder order of a card payment in progress goes with its cart (pending_order.py):
        # //// Frappe gives the number of a cart deleted last back to the series, and a new cart would meet it.
        from webshop.webshop.shopping_cart import pending_order

        pending_order.release(existing_quotation)
        frappe.delete_doc("Quotation", existing_quotation, force=True, ignore_permissions=True)
        return None

    # If a quotation exists and we don't have any items, return it
    if existing_quotation and not items:
        return {
            'success': True,
            'quotation_id': existing_quotation,
            'guest_session_id': guest_session_id
        }

    # If no quotation and no items, return None
    if not items:
        return None

    # Get required parameters
    company = frappe.db.get_single_value("Webshop Settings", "company")
    settings = frappe.get_doc("Webshop Settings", "Webshop Settings")
    guest_customer = settings.guest_customer
    # Guess the territory
    territory = guess_territory()

    if existing_quotation:
        quotation = frappe.get_doc("Quotation", existing_quotation)
        quotation.items = []
        quotation.territory = territory
    else:
        quotation = frappe.get_doc({
            "doctype": "Quotation",
            "naming_series": settings.quotation_series or "QTN-CART-",
            "quotation_to": "Customer",
            "party_name": guest_customer,
            "customer_name": guest_customer,
            "company": company,
            "territory": territory,
            "order_type": "Shopping Cart",
            "status": "Draft",
            "docstatus": 0,
            "__islocal": 1,
            "guest_session_id": guest_session_id
        })

    # Add items to the quotation
    for item in items:
        # //// Neoffice — multi-warehouse: a line carrying its stock source
        # //// keeps it across the guest-cart rebuild; only sourceless lines
        # //// fall back to the historical website_warehouse lookup.
        item_dict = {
            "doctype": "Quotation Item",
            "item_code": item.get("item_code"),
            "qty": item.get("qty", 1),
            "warehouse": item.get("warehouse")
            or frappe.get_cached_value(
                "Website Item",
                {"item_code": item.get("item_code")},
                "website_warehouse",
            ),
        }
        
        # Check if it's a gift card item
        if is_gift_card_item(item.get("item_code")):
            if item.get("rate"):
                item_dict["rate"] = item.get("rate")
            if item.get("price_list_rate"):
                item_dict["price_list_rate"] = item.get("price_list_rate")
            if item.get("gift_card_data"):
                item_dict["gift_card_data"] = item.get("gift_card_data")
            
        quotation.append("items", item_dict)

    # Set default values to avoid NoneType errors
    quotation.conversion_rate = quotation.conversion_rate or 1
    quotation.plc_conversion_rate = quotation.plc_conversion_rate or 1
    
    # Set permission flags early to avoid permission errors
    quotation.flags.ignore_permissions = True
    quotation.flags.ignore_mandatory = True
    
    # //// Neoffice — #277: priced with the shop's rights, saved and handed back below.
    with shop_rights():
        apply_cart_settings(guest_customer, quotation)
        quotation.run_method("set_missing_values")
        quotation.run_method("calculate_taxes_and_totals")
    
    
    # Ensure totals are not None
    if quotation.grand_total is None:
        quotation.grand_total = quotation.total or 0
    if quotation.base_grand_total is None:
        quotation.base_grand_total = quotation.grand_total * quotation.conversion_rate

    # Save the quotation
    quotation.flags.ignore_permissions = True
    quotation.flags.ignore_mandatory = True
    save_as_shop(quotation, ignore_permissions=True)  # //// Neoffice — #277

    # Set the cookie guest_session_id
    if hasattr(frappe.local, 'cookie_manager'):
        frappe.local.cookie_manager.set_cookie('guest_session_id', guest_session_id)
        # Set quotation name in cookies
        frappe.local.cookie_manager.set_cookie('quotation_name', quotation.name)

    result = {
        'success': True,
        'quotation_id': quotation.name,
        'guest_session_id': guest_session_id,
        'items': items
    }
    return result

# //// Neoffice — test_guest_quotation is gone: a guest endpoint nothing called, which logged its traceback
# //// as a title (too long for one, so the Error Log insert failed and the traceback went back to the
# //// visitor) (#2296).

def check_and_merge_guest_cart():
    """
    Check if a guest cart merge is necessary and possible.
    This function can be called at any time, it will check the necessary conditions.
    """
    try:        
        # If user is Guest, no need to merge
        if frappe.session.user == 'Guest':
            return

        # Check for a guest_session_id in the cookies
        if not hasattr(frappe, 'request') or not frappe.request:
            return
            
        guest_session_id = frappe.request.cookies.get('guest_session_id')
        
        if not guest_session_id:
            return

        # Get customer for logged in user
        try:
            customer = get_party()
        except Exception as e:
            frappe.log_error("DEBUG: Error getting customer", e)
            return
        
        if not customer:
            return

        # Check if customer is guest customer
        try:
            settings = frappe.get_cached_doc("Webshop Settings")
        except Exception as e:
            frappe.log_error("DEBUG: Error getting settings", e)
            return
            
        if customer.name == settings.guest_customer:
            return

        # Check if user already has an active quotation
        try:
            guest_quotation = frappe.get_all(
                'Quotation',
                filters={
                    'guest_session_id': guest_session_id,
                    'party_name': settings.guest_customer,
                    'docstatus': 0,
                    'order_type': 'Shopping Cart'
                },
                limit=1
            )
        except Exception as e:
            frappe.log_error("DEBUG: Error getting guest quotation", e)
            return

        if not guest_quotation:
            if hasattr(frappe.local, "cookie_manager"):
                frappe.local.cookie_manager.delete_cookie("guest_session_id")
            return

        # Get the complete guest quotation
        try:
            guest_doc = frappe.get_doc('Quotation', guest_quotation[0].name)
        except Exception as e:
            frappe.log_error("DEBUG: Error getting guest quotation", e)
            return

        # Check if user already has an active quotation
        try:
            user_quotation = frappe.get_all(
                "Quotation",
                fields=["name"],
                filters={
                    "party_name": customer.name,
                    "contact_email": get_email_address(),  # //// Neoffice (16) — the e-mail, as cart.py stores it
                    "order_type": "Shopping Cart",
                    "docstatus": 0,
                },
                order_by="modified desc",
                limit_page_length=1,
            )

            if user_quotation:
                user_doc = frappe.get_doc("Quotation", user_quotation[0].name)
            else:
                # Create a new quotation
                company = settings.company
                user_doc = frappe.get_doc({
                    "doctype": "Quotation",
                    "naming_series": settings.quotation_series or "QTN-CART-",
                    "quotation_to": customer.doctype,
                    "company": company,
                    "order_type": "Shopping Cart",
                    "status": "Draft",
                    "docstatus": 0,
                    "__islocal": 1,
                    "party_name": customer.name,
                })
                
                # Get contact that belongs to this customer
                contact_person = frappe.db.sql("""
                    SELECT c.name 
                    FROM `tabContact` c
                    JOIN `tabDynamic Link` dl ON dl.parent = c.name
                    WHERE dl.link_doctype = %s 
                    AND dl.link_name = %s
                    AND dl.parenttype = 'Contact'
                    ORDER BY c.is_primary_contact DESC, c.creation ASC
                    LIMIT 1
                """, (customer.doctype, customer.name), as_dict=True)
                
                if contact_person:
                    user_doc.contact_person = contact_person[0].name
                else:
                    user_doc.contact_person = None
                    
                # //// Neoffice (16) — the cart carries the user's e-mail (upstream 16, get_email_address), not the user ID
                user_doc.contact_email = get_email_address()
                
                user_doc.flags.ignore_permissions = True
                # //// Neoffice — #277: the customer who just signed in reads no Item.
                with shop_rights():
                    user_doc.run_method("set_missing_values")
                    apply_cart_settings(customer, user_doc)
                            
            # Merge items
            # //// Neoffice — multi-warehouse: merge guest lines into the user
            # //// cart per (item_code, warehouse) so a same-item line on
            # //// another stock source stays its own line with its own lead
            # //// time. Sourceless lines merge on item_code as before.
            if guest_doc.items:
                existing_items = {
                    (item.item_code, item.warehouse or None): item
                    for item in user_doc.items
                }
                for item in guest_doc.items:
                    key = (item.item_code, item.warehouse or None)
                    if key in existing_items:
                        existing_items[key].qty += item.qty
                    else:
                        user_doc.append('items', {
                            'item_code': item.item_code,
                            'qty': item.qty,
                            'rate': item.rate,
                            'warehouse': item.warehouse
                        })
            
            user_doc.flags.ignore_permissions = True
            save_as_shop(user_doc, ignore_permissions=True)  # //// Neoffice — #277
            frappe.db.commit()
            
            # Delete the guest quotation
            guest_doc.flags.ignore_permissions = True
            guest_doc.delete(ignore_permissions=True)
            frappe.db.commit()
            
            # Delete the cookie guest_session_id
            if hasattr(frappe.local, "cookie_manager"):
                frappe.local.cookie_manager.delete_cookie("guest_session_id")
            
            frappe.msgprint(
                _('Your guest cart has been assigned to your account'),
                alert=True
            )
            
        except Exception as e:
            frappe.log_error("Error merging quotations", e)
            return

    except Exception as e:
        frappe.log_error(f"Error merging guest cart", e)
        return
