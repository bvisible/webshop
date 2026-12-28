# Copyright (c) 2015, Frappe Technologies Pvt. Ltd. and Contributors
# License: GNU General Public License v3. See license.txt
# //// Neoffice — added imports. `secrets`/`re` mint and validate gift-card codes,
# //// `json` reads the gift_card_data blob carried on the quotation items, `os`
# //// resolves the per-gateway checkout templates (3bc2d836f1, 2025-02-11 "Add gift
# //// cards and improve shopping cart"). `from locale import currency` sat here too
# //// — dead, nothing in the file ever called it; removed 2026-09-04.
# //// `random` was replaced by `secrets` on 2026-09-29: a gift card or a coupon code is a token of
# //// value and must not come from a predictable generator (maintenance#953).
import os
import json
import re
import secrets  # //// Neoffice — replaces `random`, see the header above (#953)

import frappe
import frappe.defaults
from erpnext.accounts.utils import get_account_name
from erpnext.selling.doctype.quotation.quotation import _make_sales_order
from frappe import _, throw
from frappe.rate_limiter import rate_limit  # //// Neoffice — see check_gift_cards (#953)
from frappe.contacts.doctype.address.address import get_address_display
from frappe.contacts.doctype.contact.contact import get_contact_name
# //// Neoffice — get_url and validate_email_address: the product question (create_lead_for_item_inquiry)
from frappe.utils import cint, cstr, flt, get_email_address, get_fullname, get_url, validate_email_address
from frappe.utils.nestedset import get_root_of

# //// Neoffice — see webshop/shopping_cart/shop_rights.py (#277): upstream v15 checks
# //// Item and Account read on the SESSION user inside the quotation's validate.
from webshop.webshop.shopping_cart.shop_rights import save_as_shop, shop_rights
# //// Neoffice — a card sold without VAT pays as a payment, not a discount (maintenance#2639): see gift_card_payment.py
from webshop.webshop.shopping_cart import gift_card_payment as card_payment
# //// Neoffice — added imports, and the block below is re-indented from four spaces
# //// to tabs by our editor config (no behaviour change; take OUR side on the
# //// whitespace at the merge). get_price applies Pricing Rules to a cart line — our
# //// gift cards and multi-site price lists need the resolved price, not the raw
# //// Item Price. format_currency_value honours the shop's "hide currency symbol"
# //// setting (0134ef756e, 2025-07-03). get_loyalty_program_details_with_points is
# //// the ERPNext entry point for the loyalty balance the cart spends (3bc2d836f1,
# //// 2025-02-11).
from erpnext.utilities.product import get_price
# //// Neoffice — called_over_http and public_settings: what the browser is told of the settings
# //// (_cart_settings).
from webshop.webshop.doctype.webshop_settings.webshop_settings import (
	called_over_http,
	get_shopping_cart_settings,
	public_settings,  # //// Neoffice — see above
)
from webshop.webshop.utils.product import get_web_item_qty_in_stock
# //// Neoffice — added: every amount the shop prints goes through it, so the
# //// "hide currency symbol" setting is honoured everywhere (0134ef756e, 2025-07-03).
from webshop.webshop.utils.utils import format_currency_value

# //// Neoffice — added: the loyalty balance the cart spends (3bc2d836f1, 2025-02-11 "Add gift
# //// cards and improve shopping cart"). Asked through loyalty_rights, not ERPNext directly:
# //// upstream v15.123.0 refuses its get_loyalty_program_details_with_points to a portal customer
# //// (Customer read on the session user, aea326869b); the shop checks the customer is the
# //// session's own, then asks with its rights.
from webshop.webshop.shopping_cart.loyalty_rights import (
	customer_loyalty_details,
	customer_of,
	may_see_loyalty_of,
)

# //// Neoffice — body re-indented to tabs only.
class WebsitePriceListMissingError(frappe.ValidationError):
	pass


# //// Neoffice — upstream's system_permissions() (frappe/webshop a355cdad44, backport #405, 2026-09-15) is not defined
# //// here. It swaps the session user for Administrator around a cart write; the shop already does that, once, with
# //// shop_rights() / save_as_shop() (shop_rights.py, #277), which also hand the session back field by field and keep
# //// the customer as owner of the cart. Every site upstream wraps is wrapped that way here: a second guard would be
# //// the same protection twice, and a cart written under it would belong to Administrator.


def set_cart_count(quotation=None):
	# //// Neoffice — upstream reads the cart of the signed-in user only, so an anonymous
	# //// visitor's badge always showed 0. Our shops let a visitor fill a cart before
	# //// signing in (Webshop Settings.enable_guest_cart), so the guest branch resolves —
	# //// or creates — the quotation keyed on the guest_session_id cookie. The count is
	# //// read defensively (`if quotation else 0`) because create_guest_quotation can
	# //// legitimately return nothing (3bc2d836f1, 2025-02-11).
	if cint(frappe.db.get_singles_value("Webshop Settings", "enabled")):
		if frappe.session.user == "Guest":
			# For guests, use guest cart
			from webshop.webshop.shopping_cart.guest_cart import create_guest_quotation
			result = create_guest_quotation()
			if result and result.get("success"):
				quotation = frappe.get_doc("Quotation", result.get("quotation_id"))
		else:
			# For logged in users, normal behavior
			if not quotation:
				quotation = _get_cart_quotation()
		
		cart_count = cstr(cint(quotation.get("total_qty") if quotation else 0))
		if hasattr(frappe.local, "cookie_manager"):
			frappe.local.cookie_manager.set_cookie("cart_count", cart_count)


# //// Neoffice — upstream: @frappe.whitelist(). Opened to guests because the cart
# //// drawer and the /cart page are rendered for anonymous visitors on our shops.
# //// The function itself never trusts the caller: every path resolves the party
# //// from the session, or from the guest_session_id cookie, never from an argument
# //// (3bc2d836f1, 2025-02-11).
# //// Neoffice — the B2B rule on its own, callable without building the whole cart
# //// context; get_cart_quotation() below uses it, the B2B checkout follows it.
def is_b2b_customer_group(customer_group, cart_settings=None):
	"""True when the shop runs the B2B tunnel and customer_group is one of its groups."""
	cart_settings = cart_settings or frappe.get_cached_doc("Webshop Settings")
	if not cart_settings.activate_b2b_checkout or not customer_group:
		return False
	return any(row.customer_group == customer_group for row in (cart_settings.get("b2b_customer_group") or []))


# //// Neoffice — the cart's context goes to a template, and over HTTP to the browser. The template needs
# //// the whole settings document; the browser got it too, to a visitor: the feed token, the guest
# //// customer, the assistant's settings, and read none of it. Over HTTP it gets what a page's script may
# //// read (public_settings, #711).
CART_METHOD = "webshop.webshop.shopping_cart.cart.get_cart_quotation"


def _cart_settings():
	settings = frappe.get_cached_doc("Webshop Settings")
	return public_settings(settings) if called_over_http(CART_METHOD) else settings


# //// Neoffice — added, see get_cart_quotation (maintenance#4063)
def _show_the_address_on_an_unsaved_cart(quotation, address):
	"""Put the customer's address on a cart that exists in memory only, where it has none. Nothing is written."""
	if not quotation.get("customer_address"):
		quotation.customer_address = address.name
		quotation.address_display = address.get("display")
	if not quotation.get("shipping_address_name"):
		quotation.shipping_address_name = address.name
		quotation.shipping_address = address.get("display")


@frappe.whitelist(allow_guest=True)
def get_cart_quotation(doc=None):
	party = get_party()
	# //// Neoffice — added. Upstream assumes get_party() always answers; a signed-in user
	# //// with no Customer yet (a fresh account, or a staff member browsing the shop)
	# //// raised an AttributeError on the next line. Returns an empty but well-shaped
	# //// context instead, so the page renders with an empty cart.
	if not party and frappe.session.user != "Guest":
		# If no party (guest without active cart)
		return {
			"doc": None,
			"shipping_addresses": [],
			"billing_addresses": [],
			"shipping_rules": [],
			# //// Neoffice — the browser reads the public settings (_cart_settings)
			"cart_settings": _cart_settings()
		}

	if not doc:
		# //// Neoffice — added guest branch (3bc2d836f1, 2025-02-11). Upstream builds the
		# //// cart from _get_cart_quotation(party), which needs a Customer. Here the
		# //// quotation is found by the guest_session_id cookie, and created if there is
		# //// none; every failure path returns the same empty-context shape rather than
		# //// throwing, because this runs on a page an anonymous visitor is entitled to see.
		if frappe.session.user == "Guest":
			# For guests, find existing quotation
			guest_session_id = frappe.request.cookies.get('guest_session_id')
			if guest_session_id:
				quotation = frappe.get_all(
					"Quotation",
					fields=["name"],
					filters={
						"guest_session_id": guest_session_id,
						"order_type": "Shopping Cart",
						"docstatus": 0,
						"status": "Draft"
					},
					order_by="modified desc",
					limit=1
				)
				if quotation:
					doc = frappe.get_doc("Quotation", quotation[0].name)
				else:
					# If no quotation found, create a new one
					from webshop.webshop.shopping_cart.guest_cart import create_guest_quotation
					result = create_guest_quotation()
					if result and result.get("success"):
						doc = frappe.get_doc("Quotation", result.get("quotation_id"))
					else:
						return {
							"doc": None,
							"shipping_addresses": [],
							"billing_addresses": [],
							"shipping_rules": [],
							# //// Neoffice — the browser reads the public settings (_cart_settings)
							"cart_settings": _cart_settings()
						}
			else:
				# If no guest_session_id, create a new quotation
				from webshop.webshop.shopping_cart.guest_cart import create_guest_quotation
				result = create_guest_quotation()
				if result and result.get("success"):
					doc = frappe.get_doc("Quotation", result.get("quotation_id"))
				else:
					return {
						"doc": None,
						"shipping_addresses": [],
						"billing_addresses": [],
						"shipping_rules": [],
						# //// Neoffice — the browser reads the public settings (_cart_settings)
						"cart_settings": _cart_settings()
					}
		else:
			# For logged in users, normal behavior
			quotation = _get_cart_quotation(party)
			doc = quotation
		
		if doc:
			set_cart_count(doc)

	addresses = get_address_docs(party=party)
	# //// Neoffice — a cart that is not saved yet (a customer back after an order, or who emptied the cart) takes the
	# //// address in memory only (maintenance#4063). update_cart_address reads the cart again and saves it: a cart with no
	# //// line, which our on_update hook deletes at once, so that the save failed and the empty cart of every customer
	# //// with an address answered 417 on each page. Upstream calls it for an unsaved cart too, and keeps an empty
	# //// Quotation. The address is written with the first item, when this runs on the saved cart.
	if doc and addresses and doc.is_new():
		_show_the_address_on_an_unsaved_cart(doc, addresses[0])
	# //// Neoffice — upstream: `if not doc.customer_address and addresses:`. doc can now
	# //// legitimately be None (guest with no cart yet), and this ran before any check.
	if doc and not doc.customer_address and addresses:
		update_cart_address("billing", addresses[0].name)

	# //// Neoffice — do the same for the shipping address.
	# ////
	# //// The B2C tunnel survives without one: its shipping step falls back to the
	# //// billing address unless "ship to different" is ticked. The B2B page does
	# //// not — templates/includes/cart/cart_address.html renders an address ONLY
	# //// when it is already the one on the quotation, so with no shipping address
	# //// it showed nothing at all: no picker, no way to choose, the shipping
	# //// methods stuck on "select an address first", and "Place Order" disabled
	# //// forever. A B2B customer simply could not order, with nothing on screen
	# //// saying why.
	# ////
	# //// Same address as billing, so taxes and shipping rules are unchanged.
	if doc and not doc.get("shipping_address_name") and addresses:
		update_cart_address("shipping", addresses[0].name)
		# //// update_cart_address writes to the database through its OWN copy of
		# //// the quotation; the `doc` we are about to return was loaded before
		# //// that and still shows the old value, which reads like the assignment
		# //// failed and sends whoever is debugging in the wrong direction.
		# ////
		# //// Mirrored in memory rather than reloaded: doc.reload() re-reads the
		# //// document WITH permission checks, and a Website User may not read a
		# //// Quotation directly — it turned every cart read into a 403
		# //// "Pas d'autorisation pour Devis". The value is the one just written.
		doc.shipping_address_name = addresses[0].name

	if doc:
		# Get loyalty points information
		available_loyalty_points = 0
		loyalty_points_value = 0
		loyalty_program_details = None

		# //// Neoffice — the customer by its link (customer_of), not by doc.customer_name, which is
		# //// a label and missed every customer named by series; the balance through
		# //// customer_loyalty_details (upstream refuses it to a portal customer, see the import).
		customer = customer_of(doc)
		if customer and frappe.session.user != "Guest":
			customer_loyalty_program = frappe.db.get_value(
				"Customer", customer, "loyalty_program"  # //// Neoffice — see above
			)

			if customer_loyalty_program:
				loyalty_program_details = customer_loyalty_details(customer, customer_loyalty_program)

			# //// Neoffice — None when the session may not see this customer's points
			if customer_loyalty_program and loyalty_program_details:
				import math

				# Get raw loyalty points
				raw_loyalty_points = float(loyalty_program_details.get("loyalty_points", 0))
				conversion_factor = loyalty_program_details.get("conversion_factor", 0)
				
				# Round down loyalty points to the nearest 10
				rounded_loyalty_points = math.floor(raw_loyalty_points / 10) * 10
				
				# Update the loyalty program details with rounded points
				loyalty_program_details["loyalty_points"] = rounded_loyalty_points
				
				# Set the available loyalty points to the rounded value
				available_loyalty_points = rounded_loyalty_points
				
				# Calculate loyalty points value based on rounded points
				equivalent_value = rounded_loyalty_points * conversion_factor
				from webshop.webshop.utils.utils import format_currency_value
				loyalty_points_value = format_currency_value(equivalent_value, currency=doc.currency)

	# Get customer information for B2B verification
	customer_info = None
	is_b2b_customer = False
	# //// Neoffice — was get_value("Customer", doc.customer_name, …). customer_name
	# //// is the LABEL (fetched from party_name.customer_name), while Frappe
	# //// resolves a link by its ID. They match only while customers are named
	# //// after themselves. This site names them by series, and 5 of its 202
	# //// customers already differ ("Acme Corp - 2" vs "Acme Corp"): for those,
	# //// the lookup returned None, so is_b2b_customer stayed False and a genuine
	# //// B2B customer was silently sent to the B2C checkout — with no error to
	# //// explain it. party_name is the actual link field.
	party_id = (doc.get("party_name") or doc.get("customer_name")) if doc else None
	if party_id and frappe.session.user != "Guest":
		customer_info = frappe.db.get_value("Customer", party_id, ["name", "customer_group"], as_dict=1)
		
		# Check if the customer belongs to a B2B group
		# //// Neoffice — the rule moved to is_b2b_customer_group(), shared with the quick order.
		if customer_info:
			is_b2b_customer = is_b2b_customer_group(customer_info.customer_group)

	# Get loyalty points to earn information
	loyalty_info = {}
	show_loyalty = False
	show_loyalty_for_guests = False
	
	try:
		settings = frappe.get_cached_doc("Webshop Settings")
		show_loyalty = settings.enable_loyalty_points
		show_loyalty_for_guests = settings.show_loyalty_points_for_guests if settings.enable_loyalty_points else False
		
		if settings.enable_loyalty_points and doc:
			from webshop.webshop.utils.loyalty_cart import get_loyalty_points_for_cart
			loyalty_data = get_loyalty_points_for_cart(doc)
			if loyalty_data:
				loyalty_info = loyalty_data
	except Exception as e:
		frappe.log_error("Loyalty Points Error in get_cart_quotation", str(e))

	return {
		# //// Neoffice — same reason: doc may be None for a guest with no cart.
		"doc": decorate_quotation_doc(doc) if doc else None,
		# //// Neoffice — multilingual lot 5: the lines' names in the language of the request. The document's JSON carries
		# //// the saved item_name (what was sold), so the drawer reads the display names from here.
		"display_names": {row.item_code: row.display_name for row in (doc.get("items") or []) if row.get("display_name")}
		if doc
		else {},
		"shipping_addresses": get_shipping_addresses(party),
		"billing_addresses": get_billing_addresses(party),
		# //// Neoffice — upstream passes only the party. The rules depend on the cart too
		# //// (weight, contents, and "no shipping when every line is a gift card"), so the
		# //// quotation is passed down (6d4eca593f, 2025-12-12).
		"shipping_rules": get_applicable_shipping_rules(party, doc),
		# //// Neoffice — the browser reads the public settings (_cart_settings)
		"cart_settings": _cart_settings(),
		# //// Neoffice — added to the context. Everything the checkout renders in one call:
		# //// the loyalty balance and its cash value (3bc2d836f1, 2025-02-11), whether the
		# //// customer goes through the B2B tunnel (48e2708353, 2025-03-13), and whether the
		# //// loyalty block is shown to guests. Added here rather than in a second endpoint
		# //// because the checkout was making four round-trips per step (70745ad0c3,
		# //// 2026-08-26 "supprimer les allers-retours inutiles").
		"available_loyalty_points": available_loyalty_points,
		"loyalty_points_value": loyalty_points_value,
		"loyalty_program_details": loyalty_program_details,
		"customer_info": customer_info,
		"is_b2b_customer": is_b2b_customer,
		"loyalty_info": loyalty_info,
		"show_loyalty": show_loyalty,
		"show_loyalty_for_guests": show_loyalty_for_guests,
		# //// Neoffice — the lines with no price on this site, which cart_items.html marks (#1572, see unpriced_lines)
		"unpriced_lines": [row.name for row in unpriced_lines(doc)] if doc else [],
	}


# //// Neoffice — was `if address.address_type == "Shipping"`.
# ////
# //// address_type is a LABEL in Frappe, not a permission: any address of the
# //// party may be shipped to. A customer whose only address is typed "Billing" —
# //// the default when the shop creates one, and the common case for a company
# //// with a single site — got an empty list here. On the B2B page that is fatal:
# //// cart_address.html iterates this list, so nothing was rendered, the shipping
# //// methods stayed on "select an address first", and "Place Order" could never
# //// be enabled. The customer saw a dead page with no explanation.
# ////
# //// Addresses genuinely marked for shipping still come first, so nothing
# //// changes for a shop that does type them.
@frappe.whitelist()
def get_shipping_addresses(party=None):
	if not party:
		party = get_party()
	addresses = get_address_docs(party=party)

	# //// Neoffice — upstream filters `if address.address_type == "Shipping"`, which hid
	# //// every other address from the shipping picker. An address type is a LABEL, not a
	# //// permission: a customer whose only address is typed "Billing" could not check out
	# //// at all (c36f7a3411, 2026-08-27 "le type d'adresse est une etiquette, pas une
	# //// permission"). We now sort instead of filtering — typed Shipping first, then the
	# //// flagged one, then the rest.
	def rang(address):
		if address.address_type == "Shipping":
			return 0
		return 1 if cint(address.get("is_shipping_address")) else 2

	return [
		{
			"name": address.name,
			"title": address.address_title,
			"display": address.display,
		}
		# //// Neoffice — sorted, not filtered (see rang above).
		for address in sorted(addresses, key=rang)
	]


@frappe.whitelist()
# //// Neoffice — same fix as get_shipping_addresses, for the mirror case: a
# //// customer whose only address is typed "Shipping" or "Office" could not be
# //// billed. Addresses actually typed "Billing" still come first.
def get_billing_addresses(party=None):
	if not party:
		party = get_party()
	addresses = get_address_docs(party=party)

	# //// Neoffice — same as the shipping list above: upstream filtered on the address
	# //// type and left a customer with only a "Shipping" address unable to be billed
	# //// (c36f7a3411, 2026-08-27). Sorted, not filtered.
	def rang(address):
		if address.address_type == "Billing":
			return 0
		return 1 if cint(address.get("is_primary_address")) else 2

	return [
		{
			"name": address.name,
			"title": address.address_title,
			"display": address.display,
		}
		# //// Neoffice — sorted, not filtered (see rang above).
		for address in sorted(addresses, key=rang)
	]


from webshop.webshop.utils.address import street_line


# //// Neoffice — added (2026-09-22). TWO families of gift card live on one instance,
# //// and the shop only knew one of them:
# ////
# ////   issued by the till -> coupon_type "Promotional", pos_next_gift_card = 1
# ////   issued by the shop -> coupon_type "Gift Card"
# ////
# //// A card bought at the counter and spent here was therefore read as an ordinary
# //// promotional coupon: its discount came from its Pricing Rule, its BALANCE was
# //// never read and never decremented, and `maximum_use` on those cards is 0 — no
# //// cap at all. Measured end to end on the development instance: a 15.- card
# //// granted its 15.- on a completed order, came back with 15.- still on it and
# //// `used` still at 0, and was accepted again on the very next cart. Unlimited
# //// reuse, real money. POSNext had the mirror defect on our cards (#646).
# ////
# //// The rule is POSNext's (`pos_next/api/gift_cards.py::is_gift_card`), COPIED on
# //// purpose: webshop must hold on an instance without POSNext, exactly as it must
# //// without erpnextswiss. Four lines are cheaper than a dependency.
def is_gift_card_coupon(coupon):
	"""Is this coupon a gift card — whichever side of the counter issued it?"""
	if not coupon:
		return False
	read = coupon.get if hasattr(coupon, "get") else (lambda field: getattr(coupon, field, None))
	return bool(read("coupon_type") == "Gift Card" or read("pos_next_gift_card"))


# //// Neoffice — the split is gone (spend_gift_card): what tells the families apart now is their rule.
def issued_by_the_till(coupon):
	"""A card of the till has a Pricing Rule of its own; the shop's cards of one value share theirs."""
	read = coupon.get if hasattr(coupon, "get") else (lambda field: getattr(coupon, field, None))
	return bool(read("pos_next_gift_card"))

# //// Neoffice — for both families now, `card` read under the lock of spend_gift_card (#2296).
def settle_till_card(card, used_amount):
	"""Take `used_amount` off a card of either family, in place, keeping its code.

	Returns what is left. A card that reaches zero is marked used, so nothing
	downstream offers it again.
	"""
	# //// Neoffice — rounded to the cent: 100 - 33.33 left 66.67000000000002 on the card.
	remaining = flt(flt(card.gift_card_amount) - flt(used_amount), 2)
	if remaining < 0:
		remaining = 0

	# //// Neoffice — written with db.set_value, not save() (2026-09-22). A save() on the
	# //// loaded document left the balance untouched — measured: 15.- still 15.- after
	# //// settling 10.- — while the same write through db.set_value persists. The
	# //// balance is one scalar on a coupon; it does not need a document round trip,
	# //// and a settlement that silently does nothing is the whole defect again.
	values = {"gift_card_amount": remaining}
	if not remaining:
		values["used"] = 1
	frappe.db.set_value("Coupon Code", card.name, values, update_modified=False)
	card.gift_card_amount = remaining
	return remaining


# //// Neoffice — added (maintenance#2296). A gift card pays once, for what it really paid, from the balance
# //// the database holds when the order is made. The cart notes the balance when the code is applied,
# //// nothing read it again: one card paid several carts, a card spent in full kept its balance (the till
# //// still took it), a card spent in part left a second, spendable card for the amount used, and a till
# //// card was debited for an order ERPNext then refused. The till (pos_next/api/gift_cards.py) takes the
# //// amount off the card, which keeps its code: the shop does the same now, for both families, with the
# //// row locked between the reading and the writing.
def _locked_gift_card(card_name):
	"""The card as the database holds it now, its row locked until this transaction ends."""
	fields = ["name", "coupon_type", "pricing_rule", "used", "gift_card_amount"]
	if frappe.get_meta("Coupon Code").has_field("pos_next_gift_card"):
		fields.append("pos_next_gift_card")
	return frappe.db.get_value("Coupon Code", card_name, fields, as_dict=True, for_update=True)


def ensure_gift_card_covers(quotation):
	"""Refuse a cart whose gift card no longer holds what the cart takes off. Returns the balance."""
	card = _locked_gift_card(quotation.gift_card_coupon)
	balance = flt(card.gift_card_amount, 2) if card else 0
	if flt(quotation.discount_amount, 2) > balance:
		frappe.throw(_("This gift card no longer covers this amount. Remove it from the cart and apply it again."))
	return balance


def _gift_card_rule(amount):
	"""The Pricing Rule of a shop card worth `amount`: the cards of one value share it."""
	filters = {
		"apply_on": "Transaction",
		"price_or_product_discount": "Price",
		"is_cumulative": 1,
		"valid_upto": "2999-12-31",
		"selling": 1,
		"buying": 0,
		"coupon_code_based": 1,
		"disable": 0,
		"margin_type": "Amount",
		"rate_or_discount": "Discount Amount",
		"discount_amount": amount,
	}
	rule = frappe.db.exists("Pricing Rule", filters)
	if rule:
		return rule
	return (
		frappe.get_doc({"doctype": "Pricing Rule", "title": f"{_('Gift Card')} {amount:.2f}", **filters})
		.insert(ignore_permissions=True)
		.name
	)


def _rule_follows_the_balance(card, remaining):
	"""A document naming a card takes its Pricing Rule's amount as its discount: the rule says the balance."""
	if not remaining:
		return
	if not issued_by_the_till(card):
		rule = _gift_card_rule(remaining)
		frappe.db.set_value("Coupon Code", card.name, "pricing_rule", rule, update_modified=False)
	elif card.pricing_rule:
		# as POS Next's _update_gift_card_balance writes it
		frappe.db.set_value("Pricing Rule", card.pricing_rule, "discount_amount", remaining)


def _spent_on(card_name, order):
	return frappe.db.exists(
		"Comment",
		{
			"reference_doctype": "Coupon Code",
			"reference_name": card_name,
			"comment_type": "Info",
			"content": ["like", f"%({order})%"],
		},
	)


def spend_gift_card(card_name, amount, order, strict=True):
	"""Take what `order` really spent off a gift card, once, from what the database holds now.

	Strict, a balance that no longer covers it refuses the order. Not strict, the money has already been taken at
	a gateway and the order stands: the card gives what it has, and the shortfall goes to the Error Log.
	Returns what is left on the card, None when nothing was taken.
	"""
	amount = flt(amount, 2)
	card = _locked_gift_card(card_name)
	if not card or amount <= 0 or _spent_on(card_name, order):
		return None
	if amount > flt(card.gift_card_amount, 2):
		if strict:
			frappe.throw(_("This gift card no longer covers this amount. Remove it from the cart and apply it again."))
		frappe.log_error(
			"Webshop: a gift card did not cover its order",
			f"card={card_name} order={order} asked={amount} balance={card.gift_card_amount}",
		)
	# //// Neoffice — what the card really paid, a short card included (#651, _tell_the_holder)
	before = flt(card.gift_card_amount, 2)
	remaining = settle_till_card(card, amount)
	_rule_follows_the_balance(card, remaining)
	currency = frappe.db.get_default("currency")
	frappe.get_doc(
		{
			"doctype": "Comment",
			"comment_type": "Info",
			"reference_doctype": "Coupon Code",
			"reference_name": card_name,
			"content": _("Spent: {0}. Left on the card: {1}.").format(
				format_currency_value(amount, currency=currency),
				format_currency_value(remaining, currency=currency),
			)
			# the reference _spent_on looks for, whatever the language of the sentence
			+ f" ({order})",
		}
	).insert(ignore_permissions=True)
	_tell_the_holder(card_name, order, flt(before - remaining, 2), remaining)  # //// Neoffice — #651
	return remaining


def spend_gift_card_of_invoice(invoice):
	"""The payment handler makes the order of a gateway payment and never settled its card: its invoice does.

	The money is taken by then, hence not strict. An order placed on account has settled its card already, and
	_spent_on makes this a no-op; a shop order is the only one read here.
	"""
	if invoice.docstatus != 1 or invoice.get("is_return"):
		return
	if not frappe.get_meta("Quotation").has_field("gift_card_coupon"):
		return
	for order in {row.sales_order for row in invoice.items if row.get("sales_order")}:
		row = frappe.db.get_value("Sales Order", order, ["order_type", "discount_amount"], as_dict=True)
		if not row or row.order_type != "Shopping Cart":
			continue
		cart = frappe.db.get_value("Sales Order Item", {"parent": order}, "prevdoc_docname")
		card = frappe.db.get_value("Quotation", cart, "gift_card_coupon") if cart else None
		if card:
			spend_gift_card(card, row.discount_amount, order, strict=False)


def give_gift_card_back(doc, method=None):
	"""`on_cancel` of Sales Order: a cancelled order gives back what it took off its card, used mark included."""
	if doc.order_type != "Shopping Cart" or not frappe.get_meta("Quotation").has_field("gift_card_coupon"):
		return
	# //// Neoffice — an order whose card paid by journal entry: cancelling its journal gives the card back (gift_card_payment.give_the_card_back) (#2639)
	if doc.get("gift_card_journal"):
		card_payment.cancel_the_journal_of(doc)
		return
	cart = frappe.db.get_value("Sales Order Item", {"parent": doc.name}, "prevdoc_docname")
	name = frappe.db.get_value("Quotation", cart, "gift_card_coupon") if cart else None
	if not name or not _spent_on(name, doc.name):
		return
	card = _locked_gift_card(name)
	balance = flt(flt(card.gift_card_amount) + flt(doc.discount_amount), 2)
	frappe.db.set_value("Coupon Code", name, {"gift_card_amount": balance, "used": 0}, update_modified=False)
	_rule_follows_the_balance(card, balance)


# //// Neoffice — added (maintenance#651). A gift card is a bearer card (#644): whoever holds its code spends it, and the
# //// holder is often not the customer who bought it. /gift_cards lists the signed-in customer's own cards only, so the
# //// one who spent a card saw what was left on it nowhere. Decided on 10.11.2026: the balance is shown on the order's
# //// confirmation page and in an e-mail sent when the card pays; no page that answers a typed code (a code can be
# //// guessed: the till's format holds about 41 bits).
def _masked_code(code):
	"""The end of a card's code: enough to tell two cards apart, never enough to spend one."""
	code = (code or "").strip()
	return f"…{code[-4:]}" if len(code) > 4 else code


def gift_card_of_order(order):
	"""What a shop order paid with its gift card and what the card holds after it; None without a card.

	Read from the card as it is now. A gateway order settles its card when its invoice is submitted
	(spend_gift_card_of_invoice), which can come after the buyer reaches the page: until then, what this order
	takes is taken off here, so the page and the e-mail that follows say the same.
	"""
	if not order or not frappe.get_meta("Quotation").has_field("gift_card_coupon"):
		return None
	# //// Neoffice — a card that paid by journal entry leaves the order at its full price: what it paid is the order's own field (#2639)
	fields = ["order_type", "discount_amount", "currency"]
	if card_payment.order_has_the_columns():
		fields += ["gift_card_paid_with", "gift_card_paid_amount"]
	row = frappe.db.get_value("Sales Order", order, fields, as_dict=True)
	if not row or row.order_type != "Shopping Cart" or card_payment.the_card_part(row) <= 0:
		return None
	cart = frappe.db.get_value("Sales Order Item", {"parent": order}, "prevdoc_docname")
	# //// Neoffice — the card an order paid by journal entry is named on the order itself, not on its cart's discount (#2639)
	name = row.get("gift_card_paid_with") or (frappe.db.get_value("Quotation", cart, "gift_card_coupon") if cart else None)
	if not name:
		return None
	card = frappe.db.get_value("Coupon Code", name, ["coupon_code", "gift_card_amount", "valid_upto"], as_dict=True)
	if not card:
		return None
	# //// Neoffice — what it took off: the order's discount, or what the journal entry booked (#2639)
	spent = card_payment.the_card_part(row)
	left = flt(card.gift_card_amount, 2)
	if not _spent_on(name, order):
		left = max(flt(left - spent, 2), 0)
	return frappe._dict(
		code=_masked_code(card.coupon_code),
		spent=spent,
		left=left,
		valid_upto=card.valid_upto,
		currency=row.currency,
	)


def _tell_the_holder(card_name, order, spent, left):
	"""Queue the e-mail telling the buyer of a shop order what its gift card paid and what it holds now.

	Queued for after the commit: the order or the invoice that spends the card can still fail, and this fork's
	sendmail sends at once. A failure here never fails the order.
	"""
	try:
		if flt(spent, 2) <= 0 or frappe.db.get_value("Sales Order", order, "order_type") != "Shopping Cart":
			return
		frappe.enqueue(
			"webshop.webshop.shopping_cart.cart.send_gift_card_balance",
			queue="short",
			enqueue_after_commit=True,
			card_name=card_name,
			order=order,
			spent=flt(spent, 2),
			left=flt(left, 2),
		)
	except Exception:
		frappe.log_error("Webshop: gift card balance e-mail not queued", frappe.get_traceback())


def send_gift_card_balance(card_name, order, spent, left):
	"""Background job: the gift card e-mail of one shop order, in the buyer's language."""
	row = frappe.db.get_value("Sales Order", order, ["contact_email", "owner", "currency"], as_dict=True)
	if not row:
		return
	# //// Neoffice (16) — the owner is a user ID: its e-mail is read
	recipient = row.contact_email or (get_email_address(row.owner) if row.owner not in ("Administrator", "Guest") else None)
	if not recipient or not frappe.utils.validate_email_address(recipient):
		return
	card = frappe.db.get_value("Coupon Code", card_name, ["coupon_code", "valid_upto"], as_dict=True) or frappe._dict()
	lang = frappe.db.get_value("User", recipient, "language") or frappe.db.get_default("lang") or "en"

	def money(value):
		return format_currency_value(flt(value, 2), currency=row.currency)

	paragraphs = [
		_("Your gift card {0} paid {1} of your order {2}.", lang=lang).format(
			_masked_code(card.coupon_code), money(spent), order
		),
		"<strong>" + _("Left on the card: {0}", lang=lang).format(money(left)) + "</strong>",
	]
	# //// Neoffice — gift card e-mail: the validity and the "keep the code" lines only while a balance is left; an empty card says so
	if flt(left, 2) > 0:
		if card.valid_upto:
			paragraphs.append(
				_("Valid until: {0}", lang=lang).format(frappe.utils.format_date(card.valid_upto))
			)
		paragraphs.append(
			_("Keep the code of the card: it pays your next orders until the balance is used up.", lang=lang)
		)
	else:
		paragraphs.append(_("The card is now used up.", lang=lang))
	frappe.sendmail(
		recipients=[recipient],
		subject=_("Your gift card: {0} left", lang=lang).format(money(left)),
		message="".join(f"<p>{text}</p>" for text in paragraphs),
		reference_doctype="Sales Order",
		reference_name=order,
	)



# //// Neoffice — added helper (2026-09-22). `custom_house_number` belongs to the
# //// Swiss address setup, not to ERPNext: a site without it has no such column, and
# //// asking for one is an "Unknown column" that takes the address book down with it.
def _has_house_number():
	return frappe.get_meta("Address").has_field("custom_house_number")


# //// Neoffice — added endpoint. get_billing_addresses / get_shipping_addresses
# //// filter strictly on address_type, so an address a customer created as
# //// "Office" or "Personal" — perfectly ordinary in Frappe — belonged to
# //// neither list and was simply invisible at checkout. Frappe itself puts no
# //// such restriction: any address of the party can be used for billing or
# //// shipping, address_type being a label, not a permission.
# ////
# //// This returns every address linked to the customer, with the fields the
# //// checkout form needs to prefill itself, so picking one costs no extra
# //// round trip. `preferred` marks the one Frappe would pick by default.
@frappe.whitelist()
def get_customer_addresses():
	party = get_party()
	if not party:
		return []

	names = frappe.get_all(
		"Dynamic Link",
		filters={
			"link_doctype": party.doctype,
			"link_name": party.name,
			"parenttype": "Address",
		},
		pluck="parent",
	)
	if not names:
		return []

	rows = frappe.get_all(
		"Address",
		filters={"name": ["in", names], "disabled": 0},
		fields=[
			"name", "address_title", "address_type",
			"address_line1", "address_line2", "city", "state", "pincode", "country",
			"phone", "email_id", "is_primary_address", "is_shipping_address",
			# //// Neoffice — the house number, when this site has the field (2026-09-22).
			# //// The address model is structured: address_line1 is the street ALONE, and
			# //// this payload carried it without its number, so nothing reading it could
			# //// write a complete address — the checkout's cards only escaped that because
			# //// they print `display`, which the Address Template composes server-side.
			# ////
			# //// Asked for CONDITIONALLY: `custom_house_number` is a custom field of the
			# //// Swiss setup. Naming it on a plain ERPNext — the CI, or a shop without
			# //// that app — would answer "Unknown column" and take the whole address book
			# //// down with it.
			*(["custom_house_number"] if _has_house_number() else []),
		],
		order_by="is_primary_address desc, is_shipping_address desc, address_title asc",
	)

	out = []
	for row in rows:
		out.append(
			{
				"name": row.name,
				"title": row.address_title or row.name,
				"address_type": row.address_type,
				"display": get_address_display(frappe.get_doc("Address", row.name).as_dict()),
				"address_line1": row.address_line1,
				# //// Neoffice — the number and the composed line (2026-09-22): the street
				# //// alone is not an address, and nothing reading this payload could add
				# //// what it was not given.
				"custom_house_number": row.get("custom_house_number"),
				"street_line": street_line(row),
				"address_line2": row.address_line2,
				"city": row.city,
				"state": row.state,
				"pincode": row.pincode,
				"country": row.country,
				"phone": row.phone,
				"email_id": row.email_id,
				"is_primary_address": cint(row.is_primary_address),
				"is_shipping_address": cint(row.is_shipping_address),
			}
		)
	return out


# //// Neoffice — added (#2296). This function makes a submitted order, unpaid: that is its job for the
# //// callers that settled the payment or its terms (place_offline_order, the gateway's return,
# //// Webshopsi). Its web door asked nothing, so on a shop with a checkout page any signed-in customer
# //// ordered on credit the shop never offered them, around the methods of their group. Over HTTP it now
# //// follows what the shop shows that customer: the B2B checkout of the groups it names, the classic
# //// cart's button where there is no checkout page, nothing where the shop only takes requests for a
# //// quote, and otherwise a cart with nothing left to pay.
PLACE_ORDER_METHOD = "webshop.webshop.shopping_cart.cart.place_order"


def _refuse_terms_the_shop_did_not_offer(quotation):
	if not called_over_http(PLACE_ORDER_METHOD):
		return
	settings = frappe.get_cached_doc("Webshop Settings")
	group = frappe.db.get_value("Customer", quotation.party_name, "customer_group")
	if is_b2b_customer_group(group, settings):
		return
	if not cint(settings.enable_checkout):
		frappe.throw(_("This shop takes requests for a quote, not orders."))
	if cint(settings.enable_checkout_page) and flt(quotation.rounded_total or quotation.grand_total) > 0:
		frappe.throw(_("This order has an amount to pay. Please choose a payment method."))


# //// Neoffice — added functions (neoffice-maintenance#1572). The cart is one quotation for every site of an instance,
# //// and each site prices it on its own list: a line put in the cart on a site that sells the item came back at 0.00
# //// on a site whose list has no price for it, and the checkout ordered it at 0.00. Such a line is marked in the cart
# //// (cart_items.html) and refused by every door that orders or pays a cart: place_order, the payment request of the
# //// card checkout (payment_handler) and the placeholder order every online payment is raised on (pending_order).
def unpriced_lines(quotation):
	"""The cart's lines that have no price on the list the cart is priced at, which it shows at 0.00.

	A line is unpriced when the pricing found no rate for it (its rate and its list rate are both 0) and neither
	the item nor its template has a valid Item Price on the cart's list. A free item of a pricing rule, a gift card
	(its amount is the one chosen) and a booking's companion line (priced by the booking) are never counted, and an
	item the list sells at 0 on purpose keeps its Item Price, so it is not counted either.
	"""
	if not quotation:
		return []
	from webshop.webshop.utils.customer_pricing import list_rates

	price_list = quotation.get("selling_price_list")
	out = []
	for row in quotation.get("items") or []:
		if flt(row.get("rate")) or flt(row.get("price_list_rate")):
			continue
		if row.get("is_free_item") or row.get("gift_card_data") or row.get("booking_extra_of"):
			continue
		if not row.get("item_code") or is_gift_card_item(row.item_code):
			continue
		codes = [row.item_code]
		template = frappe.db.get_value("Item", row.item_code, "variant_of")
		if template:
			codes.append(template)
		if price_list and list_rates(codes, price_list):
			continue
		out.append(row)
	return out


def unpriced_message(rows):
	"""What the buyer reads when a cart with unpriced lines is ordered or paid."""
	names = ", ".join(sorted({row.get("item_name") or row.get("item_code") for row in rows}))
	return _("No price on this site for: {0}. Remove these lines from your cart to place your order.").format(names)


def refuse_unpriced_lines(quotation):
	rows = unpriced_lines(quotation)
	if rows:
		frappe.throw(unpriced_message(rows), title=_("Not sold on this site"))


# //// Neoffice — the gate of #2274 asks this line why no permission of Frappe's is checked.
@frappe.whitelist()
def place_order():  # permission-check: ok the session's own cart, no argument
	quotation = _get_cart_quotation()
	_refuse_terms_the_shop_did_not_offer(quotation)  # //// Neoffice — see the function
	# //// Neoffice — a line with no price on this site is not ordered at 0.00 (see unpriced_lines, #1572). Money a gateway
	# //// already took concludes its order as before (PaymentRequest.on_payment_authorized sets the flag): refusing then
	# //// would keep the money with no order, and the cart was checked when its payment request was raised.
	if not frappe.flags.get("webshop_payment_is_in"):
		refuse_unpriced_lines(quotation)
	cart_settings = frappe.get_cached_doc("Webshop Settings")
	quotation.company = cart_settings.company
	
	# Save the coupon info for later use
	# //// Neoffice — added block (618eedfdb8, 2025-03-24 "Feat gift card split"; f114dc4b5d, 2025-12-12).
	# //// Upstream knows coupons, not gift cards: a coupon is spent whole or not at all, a gift card pays part
	# //// of an order and keeps the rest. temp_coupon_code is read here because the code is entered on the
	# //// cart, before the quotation is submitted.
	coupon_data = None

	# Check if we have a stored coupon in temp_coupon_code
	if hasattr(quotation, "temp_coupon_code") and quotation.temp_coupon_code:
		coupon_data = {
			"coupon_code": quotation.temp_coupon_code
		}

	# //// Neoffice — no split any more: see spend_gift_card
	# Check if this is a gift card
	if hasattr(quotation, "gift_card_coupon") and quotation.gift_card_coupon and \
	   hasattr(quotation, "gift_card_original_amount") and quotation.gift_card_original_amount:

		# //// Neoffice — the balance the database holds NOW, its row locked until this order is committed. This
		# //// read the amount the cart noted when the code was applied, so a card on two carts paid both (see
		# //// spend_gift_card).
		gift_card_amount = ensure_gift_card_covers(quotation)
		order_total = flt(quotation.grand_total)

		# Double-check that discount is applied correctly
		if flt(quotation.discount_amount) == 0 and order_total > 0:
			# Apply the card, up to the order total
			quotation.apply_discount_on = "Grand Total"
			quotation.discount_amount = min(gift_card_amount, order_total)
			quotation.flags.ignore_permissions = True
			save_as_shop(quotation)  # //// Neoffice — #277

		# Store gift card data for processing after sales order creation
		if not coupon_data:
			coupon_data = {}

		# //// Neoffice — the card's name: the amount is the order's, the balance the database's
		coupon_data.update({"is_gift_card": True, "gift_card_coupon": quotation.gift_card_coupon})

	quotation.flags.ignore_permissions = True
	save_as_shop(quotation, submit=True)  # //// Neoffice — #277

	if quotation.quotation_to == "Lead" and quotation.party_name:
		# company used to create customer accounts
		frappe.defaults.set_user_default("company", quotation.company)

	if not (quotation.shipping_address_name or quotation.customer_address):
		frappe.throw(_("Set Shipping Address or Billing Address"))

	# //// Neoffice — added. Upstream leaves the quotation in draft and lets
	# //// _make_sales_order submit it. Our checkout can reach this point from a PSP
	# //// callback where the quotation was already saved but not submitted, and
	# //// _make_sales_order then refused it (eb8089afc5, 2025-12-11 "Submit quotation
	# //// before creating Sales Order in payment handler").
	# Submit quotation if it's still in draft state
	if quotation.docstatus == 0:
		quotation.flags.ignore_permissions = True
		save_as_shop(quotation, submit=True)  # //// Neoffice — #277

	# //// Neoffice — mapped with the shop's rights (shop_rights, #277): the mapper prices every line
	# //// again (set_missing_values -> _get_item_details), and upstream v15.123.0 reads the Item there
	# //// on the SESSION user (item.check_permission()), which a portal customer may not. The order is
	# //// saved and submitted the same way below.
	with shop_rights():
		mapped_order = _make_sales_order(quotation.name, ignore_permissions=True)
	sales_order = frappe.get_doc(mapped_order)
	sales_order.payment_schedule = []
	
	# //// Neoffice — the split that stood here is gone: see the end of this function
	if coupon_data:
		# //// Neoffice — a gift card pays, it is not named on the order. On `coupon_code` it brought its Pricing
		# //// Rule back, whose amount became the order's discount (refused when it exceeds the order: a rule says
		# //// the whole card, not what this order spends), and ERPNext's count of uses, which refuses a till card
		# //// on its `maximum_use` of 0. The discount is the cart's; the card is settled once the order is
		# //// submitted, below.
		if coupon_data.get("is_gift_card"):
			if quotation.discount_amount:
				sales_order.apply_discount_on = "Grand Total"
				sales_order.discount_amount = quotation.discount_amount
				# //// Neoffice — a card sold without VAT pays as a payment (maintenance#2639): the order keeps its full price,
				# //// says what the card pays, and the journal that books it is made once the order is submitted, below.
				card_payment.put_the_card_on_the_order(sales_order, quotation)

		elif "coupon_code" in coupon_data:
			# Set coupon code in the sales order
			sales_order.coupon_code = coupon_data["coupon_code"]
			
			# Keep the discount amount from the quotation
			if quotation.discount_amount:
				sales_order.apply_discount_on = "Grand Total"
				sales_order.discount_amount = quotation.discount_amount
		# //// Neoffice — the branch of a card named on the order went with the split

	# Check if all items are gift cards
	if quotation.items and len(quotation.items) == 1:
		first_item = quotation.items[0]
		if is_gift_card_item(first_item.item_code):
			sales_order.skip_delivery_note = 1

	# //// Neoffice — multi-warehouse: the line's warehouse is the source the
	# //// shopper chose — never overwrite it here (the historical overwrite is
	# //// what killed per-line sources at order time). Validate each line
	# //// against ITS source (own basis: Bin or Item field). Feature off: the
	# //// historical overwrite + single-warehouse validation are kept as is.
	from webshop.webshop.multi_warehouse import sources as mw_sources

	multi_enabled = mw_sources.is_enabled(cart_settings)

	if not cint(cart_settings.allow_items_not_in_stock):
		for item in sales_order.get("items"):
			# //// Neoffice — multi-warehouse (5bf2e88a1b, 2026-08-25). Upstream forces every line
			# //// onto the Website Item's single website_warehouse. When the shop sells from
			# //// several sources, the line already carries the warehouse the buyer chose and
			# //// overwriting it would move the order to the wrong stock.
			if not multi_enabled:
				item.warehouse = frappe.db.get_value(
					"Website Item", {"item_code": item.item_code}, "website_warehouse"
				)
			is_stock_item = frappe.db.get_value("Item", item.item_code, "is_stock_item")

			if is_stock_item:
				# //// Neoffice — the stock check follows the same rule: ask the CHOSEN source for its
				# //// quantity (a supplier source answers on its lead time, not on stock), fall back
				# //// to the line's warehouse, and only then to upstream's website_warehouse
				# //// (5bf2e88a1b, 2026-08-25).
				source_row = (
					mw_sources.get_source_for_warehouse(item.warehouse, cart_settings)
					if multi_enabled
					else None
				)
				# //// Neoffice — see the source_row block above (multi-warehouse stock check).
				if source_row:
					source_qty = mw_sources.get_source_qty(item.item_code, source_row)
					item_stock = frappe._dict(
						{"in_stock": 1 if source_qty > 0 else 0, "stock_qty": source_qty}
					)
				elif multi_enabled and item.warehouse:
					item_stock = get_web_item_qty_in_stock(
						item.item_code, "website_warehouse", warehouse=item.warehouse
					)
				else:
					item_stock = get_web_item_qty_in_stock(
						item.item_code, "website_warehouse"
					)
				if not cint(item_stock.in_stock):
					throw(_("{0} Not in Stock").format(item.item_code))
				if item.qty > item_stock.stock_qty:
					throw(_("Only {0} in Stock for item {1}").format(item_stock.stock_qty, item.item_code))

	# //// Neoffice — multi-warehouse: promise a delivery date per line from its
	# //// source's lead time (order_type "Shopping Cart" skips ERPNext's own
	# //// delivery_date computation), header = latest line.
	if multi_enabled:
		_set_delivery_dates_from_sources(sales_order, cart_settings)

	sales_order.flags.ignore_permissions = True
	_check_the_buyer_s_standing(sales_order)  # //// Neoffice — before the shop's rights, see the function
	# //// Neoffice — saved and submitted with the shop's rights, then handed back to the buyer as owner
	# //// (save_as_shop, #277): validate prices every line again, and upstream v15.123.0 reads the Item
	# //// on the SESSION user there. Before, this ran in the buyer's session.
	save_as_shop(sales_order)
	save_as_shop(sales_order, submit=True)

	# //// Neoffice — the card pays last, its row locked since the top of this function: an order that failed
	# //// has cost it nothing (handle_direct_order swallows the failure and the POST commits what came before
	# //// it). The split that stood before the order wrote a spendable card for the amount used, and cut the
	# //// original from a snapshot.
	if coupon_data and coupon_data.get("is_gift_card"):
		# //// Neoffice — a card that pays by journal entry is taken off and booked together (maintenance#2639)
		if sales_order.get("gift_card_paid_amount"):
			card_payment.book_the_card(sales_order)
		else:
			spend_gift_card(coupon_data["gift_card_coupon"], sales_order.discount_amount, sales_order.name)

	if hasattr(frappe.local, "cookie_manager"):
		frappe.local.cookie_manager.delete_cookie("cart_count")

	return sales_order.name


# //// Neoffice — added function (no upstream equivalent). The two rules ERPNext decides on the SESSION user's
# //// roles when an order is saved and submitted: a frozen customer (Accounts Settings frozen_accounts_modifier)
# //// and the credit limit (credit_controller). place_order now saves the order with the shop's rights (#277:
# //// upstream v15.123.0 reads the Item on the session user), and Administrator holds every role, so a shop
# //// that names those roles would take an order on account from a frozen customer or one over their limit.
# //// Asked here, in the buyer's session, with ERPNext's own functions: on submit the order already counts in
# //// the customer's outstanding, so it is added as extra_amount, as SalesOrder.check_credit_limit sees it.
def _check_the_buyer_s_standing(sales_order):
	from erpnext.accounts.party import validate_party_frozen_disabled
	from erpnext.selling.doctype.customer.customer import check_credit_limit

	# //// Neoffice — ERPNext 16 reads who may order for a frozen customer on the company, and asks for the company first
	party = ("Customer", sales_order.customer)
	if int(str(frappe.__version__).split(".")[0]) >= 16:
		party = (sales_order.company, *party)
	validate_party_frozen_disabled(*party)
	bypass = frappe.db.get_value(
		"Customer Credit Limit",
		{"parent": sales_order.customer, "parenttype": "Customer", "company": sales_order.company},
		"bypass_credit_limit_check",
	)
	if not cint(bypass):
		check_credit_limit(sales_order.customer, sales_order.company, extra_amount=flt(sales_order.base_grand_total))


# //// Neoffice — process_gift_card_on_submit and process_gift_card_split are gone: no hooks.py ever named
# //// them, and what they meant to do (a new card, the original cut from a snapshot) is spend_gift_card's
# //// job, once (#2296).


@frappe.whitelist()
def request_for_quotation():
	quotation = _get_cart_quotation()
	quotation.flags.ignore_permissions = True

	# //// Neoffice — #277: the customer's session reads neither Item nor Account.
	if get_shopping_cart_settings().save_quotations_as_draft:
		save_as_shop(quotation)
	else:
		save_as_shop(quotation, submit=True)

	return quotation.name


# //// Neoffice — added helper (multi-warehouse). Warehouse of the first cart
# //// line already holding this item, guest or logged-in, so an implicit add
# //// (grid button, +1 spinner) keeps feeding the source the shopper already
# //// chose instead of silently moving the line.
def _find_existing_line_warehouse(item_code):
	quotation_name = None
	if frappe.session.user == "Guest":
		guest_session_id = (
			frappe.request.cookies.get("guest_session_id") if frappe.request else None
		)
		if guest_session_id:
			quotation_name = frappe.db.get_value(
				"Quotation",
				{"guest_session_id": guest_session_id, "docstatus": 0, "status": "Draft"},
				"name",
			)
	else:
		party = get_party()
		if party:
			quotation_name = frappe.db.get_value(
				"Quotation",
				{
					"party_name": party.name,
					"contact_email": get_email_address(),  # //// Neoffice (16) — stored as the e-mail
					"order_type": "Shopping Cart",
					"docstatus": 0,
				},
				"name",
			)

	if not quotation_name:
		return None

	return frappe.db.get_value(
		"Quotation Item",
		{"parent": quotation_name, "item_code": item_code},
		"warehouse",
		order_by="idx asc",
	)


# //// Neoffice — added helper (multi-warehouse). Sets delivery_date per Sales
# //// Order line from its source's lead time and the header to the latest
# //// line. Called by both order paths (place_order and the payment handler);
# //// ERPNext's own delivery_date logic does not run for order_type
# //// "Shopping Cart".
def _set_delivery_dates_from_sources(sales_order, cart_settings=None):
	from webshop.webshop.multi_warehouse import sources as mw_sources
	from webshop.webshop.multi_warehouse.delays import estimate_delivery_date

	cart_settings = cart_settings or frappe.get_cached_doc("Webshop Settings")
	latest = None
	for item in sales_order.get("items") or []:
		source_row = mw_sources.get_source_for_warehouse(item.warehouse, cart_settings)
		if source_row:
			item.delivery_date = estimate_delivery_date(source_row)
			if not latest or item.delivery_date > latest:
				latest = item.delivery_date
	if latest:
		sales_order.delivery_date = latest


# //// Neoffice — added helper (no upstream equivalent).
# ////
# //// Cancels the payment requests of a cart that were never honoured, so the
# //// quotation they point at can be deleted. Only Draft and Failed ones: a
# //// request that actually succeeded belongs to a real order and is never
# //// touched here.
# ////
# //// Exists because a customer whose card was declined could no longer empty
# //// their cart — see the LinkExistsError branch in update_cart.
def _release_abandoned_cart_reminders(quotation_name):
	"""Drop the reminders sent about this cart, so the emptied cart can be deleted."""
	if not frappe.db.exists("DocType", "Abandoned Cart Reminder"):
		return
	for name in frappe.get_all("Abandoned Cart Reminder", filters={"quotation": quotation_name}, pluck="name"):
		frappe.delete_doc("Abandoned Cart Reminder", name, ignore_permissions=True, force=True)


# //// Neoffice — added helper (2026-09-22).
# ////
# //// A payment request that never succeeded cannot always be released either: the
# //// payments app records each attempt as a Payment Intent, and an intent linking
# //// the request stops it from being deleted. Measured on osiris — an abandoned
# //// Wallee attempt left a `failed` intent, which held a Draft request, which held
# //// the quotation, and the customer got a 417 on the cross of their last line.
# //// The chain is only as releasable as its last link.
# ////
# //// Only the intents that CONCLUDED NOTHING go: requires_action, processing,
# //// failed, canceled. `succeeded` and `refunded` are money, and money keeps
# //// holding its documents.
UNCONCLUDED_INTENTS = ("requires_action", "processing", "failed", "canceled")

# //// Neoffice — #951. Name of the savepoint under which ONE payment request is released.
_RELEASE_SAVEPOINT = "webshop_release_payment_request"


def _release_unconcluded_payment_intents(payment_request_name):
	"""Drop the attempts recorded against a payment request that never succeeded."""
	if not frappe.db.exists("DocType", "Payment Intent"):
		return

	intents = frappe.get_all(
		"Payment Intent",
		filters={
			"reference_doctype": "Payment Request",
			"reference_name": payment_request_name,
			"status": ["in", UNCONCLUDED_INTENTS],
		},
		# //// Neoffice — the channel and the status, for `_close_at_stripe` below.
		fields=["name", "status", "channel"],
	)
	for intent in intents:
		_close_at_stripe(intent)
		frappe.delete_doc("Payment Intent", intent.name, ignore_permissions=True, force=True)


def _close_at_stripe(intent):
	"""Close a payment by Stripe still open, before its record goes.

	//// Neoffice — added (2026-12-28). Its page stays open in another tab after the cart is emptied: deleted here and left open there,
	//// the payment took the card with nothing in the ERP to say so. One Stripe does not close (being confirmed, or paid a moment ago)
	//// keeps its request: the caller undoes and says it."""
	if intent.channel != "stripe_web" or intent.status not in ("requires_action", "processing"):
		return
	from payments.api.intent import cancel_intent

	if cancel_intent(intent.name, reason="cart_released")["status"] != "canceled":
		raise frappe.ValidationError(f"{intent.name} may still be paid: it is kept, with its request")


# //// Neoffice — `reference_doctype` and `reference_name`: the requests of a cart are raised on its placeholder order
# //// (pending_order.py), not on the quotation, since upstream ERPNext refuses a Quotation. Those raised before
# //// that change still point at the quotation, and this releases both.
def _release_unsuccessful_payment_requests(quotation_name, reference_doctype="Quotation"):
	requests = frappe.get_all(
		"Payment Request",
		filters={
			# //// Neoffice — the placeholder order or the quotation (see above).
			"reference_doctype": reference_doctype,
			"reference_name": quotation_name,
			"status": ["in", ("Draft", "Failed", "Initiated", "Requested")],
			"docstatus": ["<", 2],
		},
		fields=["name", "docstatus"],
	)
	# //// Neoffice — body of the added helper marked above. `requests` / `request` were
	# //// named `demandes` / `demande`, renamed under RULE #00 with the function itself.
	for request in requests:
		# //// Neoffice — #951. Releasing one request is ONE unit: its intents go, then the request is
		# //// cancelled or deleted. When Frappe refuses the cancel (LinkExistsError) it has already
		# //// written docstatus 2 and run on_cancel by the time it raises, and this loop carries on to the
		# //// next request, so the half-done cancellation was kept with the rest of the operation, and the
		# //// intents deleted just before it with it. The savepoint puts the request and its intents back
		# //// as they were.
		frappe.db.savepoint(_RELEASE_SAVEPOINT)
		try:
			# //// Neoffice — read again FOR UPDATE, and judged again: the list above was read without a lock, and a
			# //// conclusion that just made this request Paid (handle_payment_success holds its row) must not be
			# //// cancelled or deleted from under it.
			doc = frappe.get_doc("Payment Request", request.name, for_update=True)
			if doc.docstatus >= 2 or doc.status not in ("Draft", "Failed", "Initiated", "Requested"):
				frappe.db.release_savepoint(_RELEASE_SAVEPOINT)
				continue
			_release_unconcluded_payment_intents(request.name)
			# //// Neoffice — `doc` is the one read above, under lock (it was read here, without).
			doc.flags.ignore_permissions = True
			if doc.docstatus == 1:
				doc.cancel()
			else:
				doc.delete()
		except Exception:
			# //// Neoffice — #951. Undone BEFORE the error is logged: a log written first would be undone with it.
			frappe.db.rollback(save_point=_RELEASE_SAVEPOINT)
			# //// A request we cannot release must not fail the operation: the delete
			# //// that follows will say whether it still blocks, and the error will
			# //// then surface with its real cause.
			frappe.log_error(
				"Webshop: could not release a payment request",
				frappe.get_traceback(),
			)
			frappe.clear_messages()
		else:
			frappe.db.release_savepoint(_RELEASE_SAVEPOINT)  # //// Neoffice — #951


# //// Neoffice — the stock rule of one cart line, split out of update_cart so the
# //// reseller's quick order (quick_order/api.py) validates forty lines by the very same
# //// rule instead of a copy. update_cart's behaviour and messages are unchanged.
def _existing_cart_qty(item_code, warehouse=None):
	"""Quantity of item_code already in the visitor's cart — on that source when given."""
	line_filters = {"item_code": item_code}
	if warehouse:
		line_filters["warehouse"] = warehouse
	quotation_name = None
	if frappe.session.user == "Guest":
		guest_session_id = frappe.request.cookies.get("guest_session_id") if frappe.request else None
		if guest_session_id:
			quotation_name = frappe.db.get_value(
				"Quotation",
				{"guest_session_id": guest_session_id, "docstatus": 0, "status": "Draft"},
				"name",
			)
	else:
		party = get_party()
		if party:
			quotation_name = frappe.db.get_value(
				"Quotation",
				{
					"party_name": party.name,
					"contact_email": get_email_address(),  # //// Neoffice (16) — stored as the e-mail
					"order_type": "Shopping Cart",
					"docstatus": 0,
				},
				"name",
			)
	if not quotation_name:
		return 0
	return flt(frappe.db.get_value("Quotation Item", dict(line_filters, parent=quotation_name), "qty") or 0)


def available_cart_qty(item_code, warehouse=None, cart_settings=None, multi_enabled=None):
	"""What the shop can promise for one line of item_code, by its own rule.

	`available` is None when nothing limits the line: the shop sells items not
	in stock, or the item is not a stock item. Otherwise it is what the targeted
	source (multi-warehouse) or the website warehouse can serve, and
	`source_label` names the source for the messages.
	"""
	from webshop.webshop.multi_warehouse import sources as mw_sources

	cart_settings = cart_settings or frappe.get_cached_doc("Webshop Settings")
	unlimited = frappe._dict(available=None, in_stock=1, source_label=None)
	if cint(cart_settings.allow_items_not_in_stock):
		return unlimited
	if not frappe.db.get_value("Item", item_code, "is_stock_item"):
		return unlimited
	if multi_enabled is None:
		multi_enabled = mw_sources.is_enabled(cart_settings)
	if multi_enabled and warehouse:
		source_row = mw_sources.get_source_for_warehouse(warehouse, cart_settings)
		if source_row:
			source_qty = mw_sources.get_source_qty(item_code, source_row)
		else:
			source_qty = get_web_item_qty_in_stock(item_code, "website_warehouse", warehouse=warehouse).stock_qty
		return frappe._dict(
			available=flt(source_qty),
			in_stock=1 if flt(source_qty) > 0 else 0,
			source_label=mw_sources.get_source_label(warehouse, cart_settings),
		)
	item_stock = get_web_item_qty_in_stock(item_code, "website_warehouse")
	return frappe._dict(available=flt(item_stock.stock_qty), in_stock=cint(item_stock.in_stock), source_label=None)


def validate_cart_line(
	item_code, qty, warehouse=None, cart_settings=None, existing_qty=0, add_qty=True, multi_enabled=None
):
	"""Refuse a line the shop cannot serve, with the messages update_cart always gave.

	Returns what available_cart_qty() found, for callers that want the figure.
	"""
	limit = available_cart_qty(item_code, warehouse, cart_settings, multi_enabled)
	if limit.available is None:
		return limit
	if not cint(limit.in_stock):
		if limit.source_label:
			frappe.throw(_("{0} is not in stock at {1}").format(item_code, limit.source_label))
		frappe.throw(_("{0} is not in stock").format(item_code))
	total_qty = (flt(existing_qty) + flt(qty)) if add_qty else flt(qty)
	if total_qty > limit.available:
		if limit.source_label:
			frappe.throw(
				_("Only {0} units available at {1} for {2}. You cannot add {3} units from this source.").format(
					int(limit.available), limit.source_label, item_code, int(total_qty)
				)
			)
		frappe.throw(
			_("Only {0} units available in stock for {1}. You cannot add {2} units to your cart.").format(
				int(limit.available), item_code, int(total_qty)
			)
		)
	return limit


# //// Neoffice — added (#2296). What a gift card line may cost: an amount of the shop's list, or any
# //// positive one where it offers a custom amount. Those two settings were read by the product page alone.
def _offered_gift_card_amount(amount):
	amount = flt(amount, 2)
	offered = {flt(value, 2) for value in frappe.get_all("Gift Card Amount", pluck="amount")}
	custom = cint(frappe.db.get_single_value("Webshop Settings", "enable_custom_amount"))
	if amount <= 0 or not (custom or amount in offered):
		frappe.throw(_("This gift card amount is not available."))
	return amount


# //// Neoffice — added (#2296). What a visitor may put in a cart by the shop's own buttons: what the shop
# //// sells, the model of a variant included, or what the cart already holds. Upstream's Item read refused
# //// the rest by accident; now that the shop prices a visitor's cart with its own rights (update_cart),
# //// this keeps the price of an item that is not on sale out of reach. A Python caller decides for itself:
# //// the booking module sells articles whose Website Item is not published, on purpose
# //// (neoffice_theme.booking.extras.ensure_sellable).
CART_BUTTONS = (
	"webshop.webshop.shopping_cart.cart.update_cart",
	"webshop.webshop.utils.cart_helpers.update_cart",
)


def _refuse_unpublished_item(item_code, qty):
	if frappe.session.user != "Guest" or qty <= 0 or not any(called_over_http(door) for door in CART_BUTTONS):
		return
	from webshop.webshop.quick_order.api import sellable_website_item

	template = frappe.db.get_value("Item", item_code, "variant_of")
	if sellable_website_item(item_code) or (template and sellable_website_item(template)):
		return
	if not _existing_cart_qty(item_code):
		frappe.throw(_("Not permitted"), frappe.PermissionError)


def _gift_card_data_at(data, amount):
	"""The line's data at the checked amount: set_price_list_and_rate reads its rate back at every save."""
	data = dict(data) if isinstance(data, dict) else {}
	# //// Neoffice — the code of a card is the server's, minted when its invoice is paid (#953): the item page chose it in the
	# //// buyer's browser (a predictable generator) and the server took it as it came. Whatever code a request carries is dropped here.
	data.pop("code", None)
	data.pop("codes", None)
	data.update(rate=amount, price_list_rate=amount)
	return data


# //// Neoffice — added (#953): the code of a gift card, minted by the server from `secrets` in the format the item page used
# //// (three groups of four letters and digits), one no card of the site already has.
GIFT_CARD_CODE_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def _new_gift_card_code():
	"""A gift card code nobody chose: twelve characters of `secrets`, as XXXX-XXXX-XXXX, free on this site."""
	for _attempt in range(20):
		code = "-".join("".join(secrets.choice(GIFT_CARD_CODE_ALPHABET) for _ in range(4)) for _ in range(3))
		if not frappe.db.exists("Coupon Code", {"coupon_code": code}):
			return code
	frappe.throw(_("Please try again"))


# //// Neoffice — added (#953): whether the cards of an invoice's line were already made. The hook runs at the invoice's submit and
# //// at each payment of it; it looked for the code the browser had chosen. The codes are the server's now, written back on the line
# //// once minted (`codes`); a line from before keeps its browser `code`, read only to find a card already made, never to make one.
def _cards_of_the_line_exist(data):
	data = data if isinstance(data, dict) else {}
	codes = [code for code in (data.get("codes") or []) if isinstance(code, str)]
	if isinstance(data.get("code"), str):
		codes.append(data["code"])
	return any(frappe.db.exists("Coupon Code", {"coupon_code": code}) for code in codes)


# //// Neoffice — multi-warehouse: `warehouse` selects the stock source of the line. None keeps the
# //// historical behaviour (single website_warehouse, or the auto-picked source when the feature is on).
# //// Cart lines merge on (item_code, warehouse) so the same item can sit in the cart once per source, each
# //// line with its own delivery estimate.
# //// Neoffice — limited, per address: every call of a visitor without a cookie stored a new Quotation. A
# //// person pressing + stays far below it. `item_code` is typed: a list reached is_gift_card_item as a
# //// filter (#2296).
@frappe.whitelist(allow_guest=True)
@rate_limit(limit=120, seconds=60)
def update_cart(
	item_code: str,
	qty,
	additional_notes=None,
	with_items=False,
	add_qty=False,
	price_list_rate=None,
	gift_card_data=None,
	warehouse=None,
):
	# //// Neoffice multi-site — on a site reserved for business accounts, filling a
	# //// cart requires an account. The guard lives here rather than in the template:
	# //// hiding a button is not a permission, and this endpoint is callable directly.
	from webshop.webshop.multi_site import require_login_to_buy

	require_login_to_buy()
	# //// Neoffice — Administrator is not a shopper (neoffice-maintenance#1763). Its cart used to mint a
	# //// Customer "Administrator" (and a Portal User row) on every instance it touched; get_party() now
	# //// answers None for it, so say why here instead of a bare "No cart found".
	if frappe.session.user == "Administrator":
		frappe.throw(
			_("The Administrator account cannot shop. Sign in with a customer account to try the shop."),
			title=_("Not a customer account"),
		)
	# //// Neoffice — the same for any other desk account (a System User: staff, the demo's own account) with no
	# //// Customer linked to it by hand: get_party() no longer makes one for it (neoffice-maintenance#2450).
	if is_desk_account(frappe.session.user) and not get_party():
		frappe.throw(
			_("This is a staff account, not a customer account. Sign in with a customer account to try the shop."),
			title=_("Not a customer account"),
		)

	# Convert gift_card_data from JSON if necessary
	if gift_card_data and isinstance(gift_card_data, str):
		try:
			gift_card_data = frappe.parse_json(gift_card_data)
		except Exception as e:
			frappe.log_error(f"Error parsing JSON", e)
			gift_card_data = None
	
	# Convert qty to integer
	try:
		qty = int(qty)
	except (TypeError, ValueError):
		frappe.throw(_("Quantity must be a valid number"))

	# //// Neoffice — 0 takes the line out, a quantity below it means nothing (maintenance#4063): upstream saves the line at
	# //// -2 as long as the cart's total stays positive, and the other lines are then sold for less.
	if qty < 0:
		frappe.throw(_("Quantity must be greater than zero"))

	_refuse_unpublished_item(item_code, qty)  # //// Neoffice — see the function

	if isinstance(add_qty, str):
		add_qty = add_qty.lower() == 'true'
	
	# Convert price_list_rate to float if provided
	if price_list_rate:
		try:
			price_list_rate = flt(price_list_rate)
		except (TypeError, ValueError):
			price_list_rate = None
	
	# Check if it's a gift card
	is_gift_card = is_gift_card_item(item_code)
	
	# Check that price can only be modified for gift cards
	# Only check if price_list_rate is explicitly passed and not None
	if price_list_rate and not is_gift_card:
		frappe.throw(_("Price can only be modified for gift cards"))

	# //// Neoffice — the amount of a gift card is one the shop offers, checked here. The request's
	# //// `gift_card_data` carried a rate of its own, which set_price_list_and_rate put back on the line: any
	# //// amount, a negative one included, which lowered the cart's total. Only what this check allowed goes
	# //// on the line (#2296).
	if is_gift_card and price_list_rate:
		price_list_rate = _offered_gift_card_amount(price_list_rate)
		gift_card_data = _gift_card_data_at(gift_card_data, price_list_rate)
	else:
		gift_card_data = None

	# //// Neoffice — multi-warehouse: resolve the target stock source of this
	# //// cart line before validating. Explicit warehouse wins; otherwise an
	# //// existing line of the item keeps its source (stable, no surprise
	# //// moves), and a first add auto-picks the first source covering the
	# //// quantity. Feature off: warehouse stays None and every path below
	# //// behaves exactly as before.
	from webshop.webshop.multi_warehouse import sources as mw_sources

	cart_settings = frappe.get_cached_doc("Webshop Settings")
	multi_enabled = mw_sources.is_enabled(cart_settings) and not is_gift_card

	if not multi_enabled:
		warehouse = None
	else:
		allowed_warehouses = mw_sources.get_allowed_warehouses(item_code, cart_settings)
		if warehouse and allowed_warehouses and warehouse not in allowed_warehouses:
			frappe.throw(_("Invalid stock source for {0}").format(item_code))
		if not warehouse and qty > 0:
			existing_line_warehouse = _find_existing_line_warehouse(item_code)
			warehouse = existing_line_warehouse or mw_sources.resolve_target_warehouse(
				item_code, qty, cart_settings
			)

	# Validate stock availability before adding to cart
	# //// Neoffice — the rule itself lives in validate_cart_line(), shared with the
	# //// reseller's quick order; only the lookup of what the cart already holds stays here.
	if qty > 0 and not is_gift_card:
		existing_qty = _existing_cart_qty(item_code, warehouse if multi_enabled else None)
		validate_cart_line(
			item_code,
			qty,
			warehouse=warehouse,
			cart_settings=cart_settings,
			existing_qty=existing_qty,
			add_qty=add_qty,
			multi_enabled=multi_enabled,
		)

	# Check if user is a guest and if guest cart is enabled
	if frappe.session.user == "Guest":
		if not frappe.db.get_single_value("Webshop Settings", "enable_guest_cart"):
			frappe.throw(_("Please log in to add items to cart"))
		
		# Import guest cart handler
		from webshop.webshop.shopping_cart.guest_cart import create_guest_quotation
		
		# Get existing quotation if it exists
		guest_session_id = frappe.request.cookies.get('guest_session_id')
		existing_quotation = None
		if guest_session_id:
			quotation = frappe.db.get_value(
				'Quotation',
				{
					'guest_session_id': guest_session_id,
					'docstatus': 0,
					'status': 'Draft'
				},
				'name'
			)
			existing_quotation = quotation if quotation is not None else None

		if existing_quotation:
			# If quotation exists, get its items
			quotation = frappe.get_doc('Quotation', existing_quotation)
			existing_items = []
			found_item = False
			for item in quotation.items:
				# //// Neoffice — multi-warehouse: a line only matches when it
				# //// targets the same source; same-item lines on another
				# //// source are kept untouched. Feature off: item_code alone,
				# //// as before.
				same_line = item.item_code == item_code and (
					not multi_enabled or (item.warehouse or None) == (warehouse or None)
				)
				if same_line:
					found_item = True
					new_qty = item.qty + qty if add_qty else qty
					if new_qty > 0:
						item_dict = {
							"item_code": item.item_code,
							"qty": new_qty,
							"warehouse": item.warehouse or warehouse,
						}
						if is_gift_card and price_list_rate:
							item_dict["rate"] = flt(price_list_rate)
							item_dict["price_list_rate"] = flt(price_list_rate)
						elif is_gift_card:
							# If it's a gift card but no new price, keep the old price
							item_dict["rate"] = item.rate
							item_dict["price_list_rate"] = item.price_list_rate
						if gift_card_data:
							item_dict["gift_card_data"] = gift_card_data
						elif is_gift_card and item.gift_card_data:
							# If it's a gift card but no new data, keep the old data
							item_dict["gift_card_data"] = item.gift_card_data
						existing_items.append(item_dict)
				else:
					item_dict = {
						"item_code": item.item_code,
						"qty": item.qty,
						# //// Neoffice — multi-warehouse: preserve the source of
						# //// untouched lines across the guest-cart rebuild.
						"warehouse": item.warehouse,
					}
					# Keep existing gift card data
					if is_gift_card_item(item.item_code):
						item_dict["rate"] = item.rate
						item_dict["price_list_rate"] = item.price_list_rate
						if item.gift_card_data:
							item_dict["gift_card_data"] = item.gift_card_data
					existing_items.append(item_dict)

			if not found_item and qty > 0:
				item_dict = {
					"item_code": item_code,
					"qty": qty,
					"warehouse": warehouse,
				}
				if is_gift_card and price_list_rate:
					item_dict["rate"] = flt(price_list_rate)
					item_dict["price_list_rate"] = flt(price_list_rate)
				if gift_card_data:
					item_dict["gift_card_data"] = gift_card_data
				existing_items.append(item_dict)
			items = existing_items
		else:
			# Otherwise, create a new quotation with the item
			item_dict = {"item_code": item_code, "qty": qty, "warehouse": warehouse}
			if is_gift_card and price_list_rate:
				item_dict["rate"] = flt(price_list_rate)
				item_dict["price_list_rate"] = flt(price_list_rate)
			if gift_card_data:
				item_dict["gift_card_data"] = gift_card_data
			items = [item_dict] if qty > 0 else []
		
		result = create_guest_quotation(items)
		# The visitor's cart was just deleted because nothing was left in it: render
		# the empty page anyway, otherwise the removed line stays on screen until the
		# next reload.
		if result is None and isinstance(items, list) and not items:
			set_cart_count(None)
			if cint(with_items):
				# The quotation was just deleted: there is nothing left to read.
				# `get_cart_quotation(None)` returns a context whose `doc` is None, and
				# the totals template asks for `doc.total` — a 500 in the visitor's face
				# for a cart they merely emptied. A fresh in-memory quotation, never
				# saved, says "zero" without inventing anything.
				# //// Neoffice — added branch (upstream has no guest cart). `empty_cart` was
				# //// named `vide`, renamed under RULE #00.
				empty_cart = frappe.new_doc("Quotation")
				# The site currency, not Webshop Settings': that doctype carries none,
				# and asking it for one raises — a 417 instead of the empty cart.
				empty_cart.currency = frappe.defaults.get_global_default("currency")
				context = {
					# //// Neoffice — the placeholder renamed just above.
					"doc": empty_cart,
					"cart_settings": frappe.get_cached_doc("Webshop Settings"),
					"shipping_addresses": [],
					"billing_addresses": [],
					"shipping_rules": [],
				}
				return {
					"items": frappe.render_template(
						"templates/includes/cart/cart_items.html", context
					),
					"total": frappe.render_template(
						"templates/includes/cart/cart_items_total.html", context
					),
					"taxes_and_totals": frappe.render_template(
						"templates/includes/cart/cart_payment_summary.html", context
					),
				}
			return {"name": None}
		if result and result.get("success"):
			quotation = frappe.get_doc("Quotation", result.get("quotation_id"))

			# //// Neoffice — with the shop's rights, as the signed-in branch below (#277): pricing asks the session
			# //// user for Item read, which a visitor does not have. Every "Add to cart" of a visitor ended in a 403
			# //// and an empty cart, by the shop's button and through a booking, since erpnext took upstream's check
			# //// (v15.123.0, merged 2026-10-20). Nothing widens what a visitor reads: see _refuse_unpublished_item.
			with shop_rights():
				apply_cart_settings(quotation=quotation)
			
			if cint(with_items):
				context = get_cart_quotation(quotation)
				return {
					"items": frappe.render_template(
						"templates/includes/cart/cart_items.html", context
					),
					"total": frappe.render_template(
						"templates/includes/cart/cart_items_total.html", context
					),
					"taxes_and_totals": frappe.render_template(
						"templates/includes/cart/cart_payment_summary.html", context
					),
				}
			# //// Neoffice — this answer goes to the browser: the public settings (_cart_settings)
			context = get_cart_quotation(quotation)
			context["cart_settings"] = public_settings(context["cart_settings"])
			return context
		return None

	quotation = _get_cart_quotation()
	
	# //// Neoffice — added guard. _get_cart_quotation() can now return None (guest with
	# //// no cart, or a cart just emptied), where upstream always got a document
	# //// (b38414f95d, 2025-11-14 "Handle None quotation in update_cart return").
	# Check if quotation exists
	if not quotation:
		return {"success": False, "message": _("No cart found")}

	empty_card = False
	if qty == 0:
		# //// Neoffice — multi-warehouse: with an explicit source, only the
		# //// line targeting it is removed; the same item on another source
		# //// stays. Feature off (or no source given): every line of the item
		# //// goes, as before.
		if multi_enabled and warehouse:
			quotation_items = [
				d
				for d in quotation.get("items", [])
				if not (
					d.item_code == item_code
					and (d.warehouse or None) == (warehouse or None)
				)
			]
		else:
			quotation_items = quotation.get("items", {"item_code": ["!=", item_code]})
		# A booking is sold as one block: the stay, its tax, its options. Removing
		# the stay has to take the rest with it HERE, before deciding whether the
		# cart is empty — otherwise the tax survives alone, the quotation is not
		# deleted, and the customer can never start over.
		quotation_items = _drop_booking_companions(quotation, item_code, quotation_items)
		if quotation_items:
			quotation.set("items", quotation_items)
		else:
			empty_card = True

	else:
		# //// Neoffice — multi-warehouse: the target source was resolved at the
		# //// top of update_cart; feature off resolves the single
		# //// website_warehouse exactly as before.
		if not multi_enabled:
			warehouse = frappe.get_cached_value(
				"Website Item", {"item_code": item_code}, "website_warehouse"
			)

		# //// Neoffice — multi-warehouse: merge on (item_code, warehouse) so
		# //// one line per source can coexist for the same item.
		if multi_enabled:
			quotation_items = [
				d
				for d in quotation.get("items", [])
				if d.item_code == item_code
				and (d.warehouse or None) == (warehouse or None)
			]
		else:
			quotation_items = quotation.get("items", {"item_code": item_code})
		if not quotation_items:
			# //// Neoffice — upstream appends the line and lets set_price_list_and_rate price it.
			# //// A gift card has no Item Price: its price IS the face value the buyer chose, so
			# //// the rate is written on the line and the chosen amount/recipient kept in
			# //// gift_card_data — otherwise the next repricing reset it to zero (3bc2d836f1,
			# //// 2025-02-11; qty > 1 f114dc4b5d, 2025-12-12).
			item_dict = {
				"doctype": "Quotation Item",
				"item_code": item_code,
				"qty": qty,
				"additional_notes": additional_notes,
				"warehouse": warehouse,
			}
			if is_gift_card and price_list_rate:
				item_dict["price_list_rate"] = flt(price_list_rate)
				item_dict["rate"] = flt(price_list_rate)
				if gift_card_data:
					item_dict["gift_card_data"] = gift_card_data
			quotation.append("items", item_dict)
		# //// Neoffice — an existing line now also carries the chosen warehouse
		# //// (multi-warehouse, 5bf2e88a1b, 2026-08-25).
		else:
			quotation_items[0].warehouse = warehouse
			quotation_items[0].additional_notes = additional_notes
			# //// Neoffice — upstream always REPLACES the quantity, so "add to cart" on a product
			# //// already in the cart reset it to 1 instead of adding. add_qty distinguishes the
			# //// two callers (the product page adds, the cart page sets); a quantity that falls
			# //// to zero removes the line (48e2708353, 2025-03-13).
			new_qty = quotation_items[0].qty + qty if add_qty else qty
			if new_qty > 0:
				quotation_items[0].qty = new_qty
				if is_gift_card and price_list_rate:
					quotation_items[0].price_list_rate = flt(price_list_rate)
					quotation_items[0].rate = flt(price_list_rate)
					if gift_card_data:
						quotation_items[0].gift_card_data = gift_card_data
			else:
				quotation.remove(quotation_items[0])
	
	# Set permissions flags before applying cart settings
	quotation.flags.ignore_permissions = True
	quotation.flags.ignore_mandatory = True
	
	# //// Neoffice — #277: pricing asks the session user for Item read; the shop does it.
	with shop_rights():
		apply_cart_settings(quotation=quotation)

	quotation.payment_schedule = []
	if not empty_card:
		# //// Neoffice — ignore_version: the cart is saved on every quantity keystroke and
		# //// each save was writing a Version row, which made a busy shop's Version table the
		# //// largest in the database for no readable history.
		save_as_shop(quotation, ignore_version=True)  # //// Neoffice — #277
	else:
		# //// Neoffice — emptying the cart deletes the quotation, and that delete
		# //// can be REFUSED: once a payment has been attempted, a Payment Request
		# //// links to it and Frappe raises LinkExistsError.
		# ////
		# //// The customer then simply cannot empty their cart — removing the last
		# //// line fails with a technical error and the line stays. Reproduced on
		# //// osiris: "Impossible de supprimer ou d'annuler, car Devis … est
		# //// associé à Requête de Paiement ACC-PRQ-…".
		# ////
		# //// Saving the quotation empty is not an option either: ERPNext requires
		# //// at least one line, so that save fails too and the whole transaction
		# //// rolls back — the line reappears and the cart is stuck for good.
		# ////
		# //// What actually blocks is a payment request that never succeeded
		# //// (Draft, or Failed after a declined card). Those carry no accounting
		# //// value, so they are cancelled — which releases the link — and the
		# //// quotation goes. A request that DID succeed is left untouched: the
		# //// cart was ordered, and that is a different story.
		try:
			quotation.delete()
			quotation = None
		except frappe.LinkExistsError:
			frappe.clear_messages()
			# //// Neoffice — added helper, renamed under RULE #00 (was
			# //// _liberer_demandes_de_paiement_infructueuses).
			_release_unsuccessful_payment_requests(quotation.name)
			# //// Neoffice — the placeholder order the cart's payment requests are raised on links the
			# //// quotation as well (pending_order.py): it goes with the cart, as its unpaid requests do.
			from webshop.webshop.shopping_cart import pending_order

			pending_order.release(quotation.name)
			# //// Neoffice — the abandoned-cart reminders (b8160bb709, 2026-09-03) link the
			# //// quotation too, and Frappe refuses to delete a linked document: a customer
			# //// who had received a reminder could no longer empty their cart — 417 on the
			# //// last line, seen on osiris. A reminder about a cart being emptied has
			# //// nothing left to remind; it goes with the cart.
			_release_abandoned_cart_reminders(quotation.name)
			quotation.delete()
			quotation = None

	set_cart_count(quotation)

	if cint(with_items):
		# //// Neoffice — added guard. get_cart_quotation reads addresses and shipping rules; a
		# //// guest legitimately has no permission on those, and upstream's version simply
		# //// threw a PermissionError at a visitor who had just added an item. The guest gets
		# //// the reduced context the cart drawer actually needs.
		try:
			context = get_cart_quotation(quotation)
		except frappe.PermissionError:
			# If permission error for guest, try with a simplified context
			if frappe.session.user == "Guest":
				context = {
					"doc": quotation,
					"cart_settings": frappe.get_cached_doc("Webshop Settings"),
					"shipping_addresses": [],
					"billing_addresses": [],
					"shipping_rules": []
				}
			else:
				raise
		return {
			"items": frappe.render_template("templates/includes/cart/cart_items.html", context),
			"total": frappe.render_template("templates/includes/cart/cart_items_total.html", context),
			"taxes_and_totals": frappe.render_template(
				"templates/includes/cart/cart_payment_summary.html", context
			),
			# //// Neoffice — the quotation itself, alongside the rendered HTML.
			# //// The context above already holds it, so this costs nothing here
			# //// and saves the caller a second round trip: the checkout used to
			# //// throw this HTML away and immediately call get_cart_quotation
			# //// to obtain the very document we had in hand.
			"doc": context.get("doc"),
		}
	else:
		# //// Neoffice — quotation may be None when the last line was removed and the cart
		# //// deleted itself (b38414f95d, 2025-11-14).
		return {"name": quotation.name if quotation else None}

@frappe.whitelist()
def get_shopping_cart_menu(context=None):
	if not context:
		context = get_cart_quotation()

	return frappe.render_template("templates/includes/cart/cart_dropdown.html", context)

@frappe.whitelist()
def add_new_address(doc):
	doc = frappe.parse_json(doc)
	doc.update({"doctype": "Address"})
	# //// Neoffice — upstream saved immediately with ignore_permissions=True. We first
	# //// link the address to the caller's own Customer and only then save WITHOUT
	# //// ignore_permissions, so the Address permission rules still apply: an unlinked
	# //// address created with ignore_permissions belonged to nobody and was invisible in
	# //// the customer's address book afterwards (4c9773bf93, 2026-01-03).
	address = frappe.get_doc(doc)

	# //// Neoffice — see above; and when the address is flagged primary, the Customer's
	# //// customer_primary_address AND its displayed primary_address text are updated —
	# //// ERPNext only fills the text when the address is saved from the desk form, so a
	# //// customer created from the checkout showed an empty address in every list
	# //// (5bcccd131a / aeddc82961, 2025-11-25 and 2025-11-30).
	# //// Neoffice — the caller's links are no longer trusted: a portal customer could link
	# //// an address to ANOTHER customer and, flagged primary, rewrite that customer's
	# //// primary address. A link is kept only when the caller may write the linked
	# //// record; the caller's own customer is always linked.
	party = get_party() if frappe.session.user != "Guest" else None
	kept = [
		link
		for link in (address.get("links") or [])
		if link.link_doctype
		and link.link_name
		and frappe.has_permission(link.link_doctype, "write", link.link_name)
	]
	address.set("links", [])
	for link in kept:
		address.append("links", {"link_doctype": link.link_doctype, "link_name": link.link_name})
	if party and not any(
		row.link_doctype == party.doctype and row.link_name == party.name for row in address.links
	):
		address.append("links", {"link_doctype": party.doctype, "link_name": party.name})
	# //// Neoffice — a Guest, or a caller linked to nothing they may write, saves nothing.
	if not address.links:
		frappe.throw(_("Not permitted"), frappe.PermissionError)

	# //// Neoffice — saved with the caller's rights, links now limited as described above.
	address.save()

	# Update customer's primary address if this is a primary address
	if address.is_primary_address:
		from frappe.contacts.doctype.address.address import get_address_display

		# Find the linked customer from address links
		for link in address.links:
			if link.link_doctype == "Customer":
				customer = frappe.get_doc("Customer", link.link_name)
				customer.customer_primary_address = address.name
				# Also set the formatted address text for display in lists
				customer.primary_address = get_address_display(address.name)
				customer.save(ignore_permissions=True)
				break

	# //// Neoffice — returns the saved address (the customer link and the primary-address
	# //// update above happen before this return).
	return address

# //// Neoffice — added: what the product question says about its product, None for a name that is not published.
def _inquiry_product(item):
	if not item:
		return None
	product = frappe.db.get_value(
		"Website Item", {"name": item, "published": 1}, ["web_item_name", "item_code", "route"], as_dict=True
	)
	if product:
		product.url = get_url("/" + (product.route or "").lstrip("/"))
	return product


# //// Neoffice — added: whether the theme's site messages take the product question (else it is a Lead, as upstream)
def _theme_installed():
	return "neoffice_theme" in frappe.get_installed_apps()


# //// Neoffice — added: the single-use token of the theme's message door, taken when the dialog opens; "" without
# //// the theme (the question then becomes a Lead, as upstream).
@frappe.whitelist(allow_guest=True)
def item_inquiry_token():
	if not _theme_installed():
		return ""
	from neoffice_theme.website_messages import issue_token

	return issue_token()


# //// Neoffice — POST and limited: the dialog posts, a question writes a Lead and a Comment, and nothing
# //// held a robot back where the theme's message door is absent. Typed: `item` reaches a filter (#2296).
@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=60)
# //// Neoffice — `item`, `token` and `website` added, `subject` and `message` optional (the dialog no
# //// longer sends a subject).
def create_lead_for_item_inquiry(  # permission-check: ok a visitor's question, limited, reads nothing back
	lead: str | dict,
	subject: str = "",
	message: str = "",
	item: str | None = None,
	token: str = "",
	website: str = "",
):
	lead = frappe.parse_json(lead)
	# //// Neoffice — the shop can only answer someone it can reach: an e-mail (checked) or a phone, one of the two
	# //// at least, refused here whatever the page sent. The dialog's required marks were the only guard.
	email = (lead.get("email_id") or "").strip()
	phone = (lead.get("phone") or "").strip()
	if email:
		email = validate_email_address(email, throw=True)
	elif len(re.sub(r"\D", "", phone)) < 8:
		frappe.throw(_("Please give an e-mail address or a phone number, so that the shop can answer you."))
	message = (message or "").strip()
	if not message:
		frappe.throw(_("Please write your question."))
	# //// Neoffice — the subject names the product, and the message carries its name, code and address: it was
	# //// "Inquiry about WEB-ITM-0317", in English, typed into a field the visitor could see and change.
	product = _inquiry_product(item)
	if product:
		subject = _("Question about {0}").format(product.web_item_name)
		# //// Neoffice — one sentence to translate, so that French puts its space before the colon
		line = _("Product: {0} ({1})").format(product.web_item_name, product.item_code)
		message = f"{message}\n\n{line}\n{product.url}"
	subject = (subject or "").strip() or _("Question about a product")
	# //// Neoffice — with the theme, a product question is a message of the site, like the contact form's: the
	# //// "Messages du site" inbox, the bell and the owner's mail, Nora's reading, the anti-spam rules. As a Lead
	# //// with a comment it told nobody, and the question sat apart from the address that could answer it.
	if _theme_installed():
		from neoffice_theme.website_messages import submit

		return submit(
			full_name=(lead.get("lead_name") or "").strip(),
			sender=email,
			phone=phone,
			subject=subject,
			message=message,
			token=token,
			website=website,
		)

	lead_doc = frappe.new_doc("Lead")
	# //// Neoffice — the checked address, not the one the page sent
	lead["email_id"], lead["phone"] = email, phone
	for fieldname in ("lead_name", "company_name", "email_id", "phone"):
		lead_doc.set(fieldname, lead.get(fieldname))

	lead_doc.set("lead_owner", "")

	# //// Neoffice — ERPNext 16 has no Lead Source: where a lead comes from is a UTM Source, in another field. Naming the
	# //// document that is gone refused the question.
	source_field, source_doctype = ("source", "Lead Source")
	if not lead_doc.meta.has_field(source_field):
		source_field, source_doctype = ("utm_source", "UTM Source")
	if not frappe.db.exists(source_doctype, "Product Inquiry"):
		source = frappe.new_doc(source_doctype)
		source.update({"source_name": "Product Inquiry", "__newname": "Product Inquiry"})
		source.insert(ignore_permissions=True)

	lead_doc.set(source_field, "Product Inquiry")  # //// Neoffice — named otherwise on ERPNext 16, see above

	try:
		lead_doc.save(ignore_permissions=True)
	except frappe.exceptions.DuplicateEntryError:
		# //// Neoffice — a question with only a phone has no address to find its Lead by
		if not lead["email_id"]:
			raise
		frappe.clear_messages()
		lead_doc = frappe.get_doc("Lead", {"email_id": lead["email_id"]})

	lead_doc.add_comment(
		"Comment",
		text="""
		<div>
			<h5>{subject}</h5>
			<p>{message}</p>
		</div>
	""".format(
			# //// Neoffice — escaped: both come from a visitor and land in the desk's timeline as HTML
			subject=frappe.utils.escape_html(subject),
			message=frappe.utils.escape_html(message),
		),
	)

	# //// Neoffice — never the document: after a DuplicateEntryError it is an existing Lead, and whoever knew
	# //// an address read the whole record, phone, notes and revenue. A new Lead and a known one answer alike
	# //// (#2296).
	return frappe._dict(name=lead_doc.name, email_id=lead["email_id"])


@frappe.whitelist()
def get_terms_and_conditions(terms_name):
	return frappe.db.get_value("Terms and Conditions", terms_name, "terms")

# //// Neoffice — upstream: @frappe.whitelist(). Guests reach this while checking out
# //// on a shop with enable_guest_cart. The body below re-reads the quotation from the
# //// session; the caller only names one of its own addresses.
# //// Neoffice — added (#2296). An address goes on a cart when it is linked to the cart's party, the
# //// signed-in customer or the shop's guest customer: the list the cart offers (get_address_docs), and
# //// what ERPNext demands of a saved quotation with a party. The Address was read under ignore_permissions
# //// and printed back, any Address by its name, to a visitor whose cart has no party.
def _refuse_foreign_address(quotation, address_name):
	if not quotation.party_name or not frappe.db.exists(
		"Dynamic Link",
		{
			"parenttype": "Address",
			"parent": address_name,
			"link_doctype": quotation.quotation_to or "Customer",
			"link_name": quotation.party_name,
		},
	):
		frappe.throw(_("Not permitted"), frappe.PermissionError)


# //// Neoffice — typed: a JSON body made a filter of `address_name` (#2296).
@frappe.whitelist(allow_guest=True)
def update_cart_address(address_type: str, address_name: str):
	# //// Neoffice — the whole body is rewritten (upstream: read the address, set it on
	# //// the quotation, save, render). ▼▼▼ What it adds:
	# ////   · a guest path — a guest has no read permission on Address, so the display is
	# ////     built from the document we just read instead of from get_*_addresses();
	# ////   · a null-safe cart (`Cart not found`) instead of an AttributeError;
	# ////   · the shipping rule is cleared when the new address is in a country the rule
	# ////     does not serve — it used to survive the change and then refuse the order at
	# ////     the payment step (6d4eca593f, 2025-12-12);
	# ////   · totals/conversion rates are defaulted before calculate_taxes_and_totals,
	# ////     which raised on a cart that had never been priced;
	# ////   · the errors are logged and turned into one message the buyer can act on.
	# //// The finally block resets frappe.flags.ignore_permissions — it must not leak to
	# //// the rest of the request. ▲▲▲
	try:
		# Temporarily ignore permissions to allow reading addresses
		frappe.flags.ignore_permissions = True

		quotation = _get_cart_quotation()
		if not quotation:
			frappe.throw(_("Cart not found"))

		_refuse_foreign_address(quotation, address_name)  # //// Neoffice — see the function
		address_doc = frappe.get_doc("Address", address_name).as_dict()
		address_display = get_address_display(address_doc)
		new_country = address_doc.get("country")

		# //// Neoffice — see the block marker above (guest display, shipping-rule country).
		if address_type.lower() == "billing":
			quotation.customer_address = address_name
			quotation.address_display = address_display
			quotation.shipping_address_name = (
				quotation.shipping_address_name or address_name
			)
			# For guests, create address info directly
			if frappe.session.user == "Guest":
				address_doc = {
					"name": address_name,
					"title": address_doc.get("address_title"),
					"display": address_display
				}
			else:
				address_doc = next(
					(doc for doc in get_billing_addresses() if doc["name"] == address_name),
					None,
				)
		elif address_type.lower() == "shipping":
			quotation.shipping_address_name = address_name
			quotation.shipping_address = address_display
			quotation.customer_address = quotation.customer_address or address_name
			# For guests, create address info directly
			if frappe.session.user == "Guest":
				address_doc = {
					"name": address_name,
					"title": address_doc.get("address_title"),
					"display": address_display
				}
			else:
				address_doc = next(
					(doc for doc in get_shipping_addresses() if doc["name"] == address_name),
					None,
				)

			# //// Neoffice — see the block marker above (6d4eca593f, 2025-12-12).
			# Check if current shipping rule is valid for the new country
			# If not, clear it so the user can select a compatible one
			if quotation.shipping_rule and new_country:
				if not _is_shipping_rule_valid_for_country(quotation.shipping_rule, new_country):
					quotation.shipping_rule = None
			
		# Set ignore_permissions flag early to avoid permission errors
		quotation.flags.ignore_permissions = True
		quotation.flags.ignore_mandatory = True
		
		# Ensure quotation has valid totals before applying settings
		if quotation.grand_total is None:
			quotation.grand_total = 0
		if quotation.base_grand_total is None:
			quotation.base_grand_total = 0
		
		# Ensure other required fields are set
		if not quotation.conversion_rate:
			quotation.conversion_rate = 1
		if not quotation.plc_conversion_rate:
			quotation.plc_conversion_rate = 1
		
		# Clear payment schedule before recalculation to avoid errors
		quotation.payment_schedule = []
		
		# For guest quotations, ensure party_name is set
		if frappe.session.user == "Guest":
			if not quotation.party_name or quotation.party_name == "Guest":
				guest_customer = frappe.db.get_single_value("Webshop Settings", "guest_customer")
				if guest_customer:
					quotation.party_name = guest_customer
					quotation.quotation_to = "Customer"
			
		# //// Neoffice — #277: priced with the shop's rights, saved and handed back below.
		with shop_rights():
			apply_cart_settings(quotation=quotation)
			quotation.run_method("set_missing_values")
			quotation.run_method("calculate_taxes_and_totals")
		
		# Ensure totals are set after calculation
		if quotation.grand_total is None:
			quotation.grand_total = quotation.total or 0
		if quotation.base_grand_total is None:
			quotation.base_grand_total = quotation.grand_total * (quotation.conversion_rate or 1)
		
		save_as_shop(quotation, ignore_permissions=True)  # //// Neoffice — #277
		
		context = get_cart_quotation(quotation)
		context["address"] = address_doc

		# //// Neoffice — same payload as upstream, but reached from inside our try/except and
		# //// after the recalculation above; the except turns any failure into one readable
		# //// message instead of a traceback in the buyer's face.
		return {
			"taxes": frappe.render_template(
				"templates/includes/order/order_taxes.html", context
			),
			"address": frappe.render_template(
				"templates/includes/cart/address_card.html", context
			),
		}
	# //// Neoffice — a refusal stays a refusal, it is no error to log and retry
	except frappe.PermissionError:
		raise
	except Exception as e:
		frappe.log_error("Cart Address Update Error", f"Error updating cart address: {str(e)}")
		frappe.throw(_("Error updating address. Please try again or contact support."))
	finally:
		# Reset the permissions flag
		frappe.flags.ignore_permissions = False

def guess_territory():
	territory = None
	geoip_country = frappe.session.get("session_country")
	if geoip_country:
		territory = frappe.db.get_value("Territory", geoip_country)

	return territory or get_root_of("Territory")

def decorate_quotation_doc(doc):
	for d in doc.get("items", []):
		item_code = d.item_code
		fields = ["web_item_name", "thumbnail", "website_image", "description", "route"]
		# //// Neoffice — a cart line for a variant showed the template's name and image;
		# //// the buyer could not tell two lines apart. The variant's own name and image are
		# //// resolved here (8f351c4819, 2025-03-18 "fix bug contact and image website
		# //// item").
		variant_item_name = None
		variant_image = None

		# Variant Item
		if not frappe.db.exists("Website Item", {"item_code": item_code}):
			variant_data = frappe.db.get_values(
				"Item",
				filters={"item_code": item_code},
				fieldname=["variant_of", "item_name", "image"],
				as_dict=True,
			)[0]
			item_code = variant_data.variant_of
			variant_item_name = variant_data.item_name
			variant_image = variant_data.image

		# Get website item data (parent/template item data for variants)
		website_item_data = frappe.db.get_value(
			"Website Item", {"item_code": item_code}, fields, as_dict=True
		) or {}
		
		d.update(website_item_data)
		
		# For variants, override with variant-specific data
		if variant_item_name:
			d.web_item_name = variant_item_name
		
		# For images: use variant image if available, otherwise use parent/template image
		if variant_image:
			d.thumbnail = variant_image
			d.website_image = variant_image
		elif not d.get("website_image") and website_item_data.get("website_image"):
			# If variant has no image, ensure parent/template image is used
			d.website_image = website_item_data.get("website_image")
			d.thumbnail = website_item_data.get("thumbnail") or website_item_data.get("website_image")

		# //// Neoffice — multi-warehouse: the line's warehouse is the source the
		# //// shopper chose — rendering the cart must not overwrite it (that
		# //// historical overwrite is what made two-source lines impossible).
		# //// Instead, decorate the line with its shopper-facing label and
		# //// delivery estimate. Feature off: historical overwrite kept as is.
		from webshop.webshop.multi_warehouse import sources as mw_sources

		if mw_sources.is_enabled():
			if not d.get("warehouse"):
				d.warehouse = frappe.get_cached_value(
					"Website Item", {"item_code": item_code}, "website_warehouse"
				)
			mw_sources.decorate_cart_line(d)
		else:
			website_warehouse = frappe.get_cached_value(
				"Website Item", {"item_code": item_code}, "website_warehouse"
			)

			# //// Neoffice — upstream sets d.warehouse unconditionally. It is now inside the
			# //// branch above: a line that already carries the warehouse the buyer chose
			# //// (multi-warehouse) must keep it (5bf2e88a1b, 2026-08-25).
			d.warehouse = website_warehouse

	# //// Neoffice — multilingual lot 5 (neoffice-maintenance#2033): the cart, the drawer and the thank-you page name each
	# //// line in the language they are read in. Display copies only (webshop/utils/localized.py): the line's saved
	# //// item_name is what was sold and stays as it was.
	from webshop.webshop.utils.localized import localize_lines

	localize_lines(doc)
	for d in doc.get("items", []):
		if d.get("display_name"):
			d.web_item_name = d.display_name
	return doc

def _get_cart_quotation(party=None):
	"""Return the open Quotation of type "Shopping Cart" or make a new one"""
	# //// Neoffice — multilingual lot 5 (neoffice-maintenance#2033): the cart remembers the language its buyer reads the
	# //// shop in (Quotation.language), so the order, its PDF and its e-mails follow. A request that says nothing (a
	# //// payment callback) leaves it as it was.
	# //// Neoffice — multilingual lot 7 (neoffice-maintenance#2035): and the buyer, if they have none yet, gets that language.
	from webshop.webshop.utils.localized import fill_customer_language, stamp_language

	return fill_customer_language(stamp_language(_get_cart_quotation_unstamped(party)))


# //// Neoffice — added, see _get_cart_quotation_unstamped.
def _the_visitors_open_cart():
	"""The name of this visitor's open cart, or None. Their key is in the cookie; the request that gives them one has it in
	`frappe.flags` (guest_cart.create_guest_quotation): the cookie is in its answer, not in its question."""
	key = (
		frappe.request.cookies.get("guest_session_id") if frappe.request else None
	) or frappe.flags.webshop_guest_session_id
	if not key:
		return None
	return frappe.db.get_value(
		"Quotation",
		{"guest_session_id": key, "order_type": "Shopping Cart", "docstatus": 0, "status": "Draft"},
		order_by="modified desc",
	)


# //// Neoffice — the body of upstream's _get_cart_quotation; the public name above stamps the shopper's language on the quotation first (localized.stamp_language)
def _get_cart_quotation_unstamped(party=None):
	"""Return the open Quotation of type "Shopping Cart" or make a new one"""
	if not party:
		party = get_party()
		# //// Neoffice — a visitor's cart is found by its key, whatever the shop's guest customer. get_party answers that
		# //// customer for every visitor, and the search by party and contact below never found the cart they had just
		# //// filled: it started an empty one. When the guest customer has an address and none for deliveries, that
		# //// happened on the first "Add to cart", which ended on "Error updating address" with nothing in the cart.
		if frappe.session.user == "Guest" and (name := _the_visitors_open_cart()):
			return frappe.get_doc("Quotation", name)
		# //// Neoffice — added guest branch: upstream returns nothing without a party, so an
		# //// anonymous visitor had no cart at all. The quotation is keyed on the
		# //// guest_session_id cookie and created on demand (3bc2d836f1, 2025-02-11).
		if not party:
			# For guests, find the last quotation
			if frappe.session.user == "Guest":
				guest_session_id = frappe.request.cookies.get('guest_session_id')
				if guest_session_id:
					quotation = frappe.get_all(
						"Quotation",
						fields=["name"],
						filters={
							"guest_session_id": guest_session_id,
							"order_type": "Shopping Cart",
							"docstatus": 0,
							"status": "Draft"
						},
						order_by="modified desc",
						limit=1
					)
					if quotation:
						return frappe.get_doc("Quotation", quotation[0].name)

				# If no quotation found, create a new one
				from webshop.webshop.shopping_cart.guest_cart import create_guest_quotation
				result = create_guest_quotation()
				if result and result.get("success"):
					return frappe.get_doc("Quotation", result.get("quotation_id"))
				return None
			return None

	email = get_email_address()
	quotation = frappe.get_all(
		"Quotation",
		fields=["name"],
		filters={
			"party_name": party.name,
			"contact_email": email,
			"order_type": "Shopping Cart",
			"docstatus": 0,
		},
		order_by="modified desc",
		limit_page_length=1,
	)

	if quotation:
		qdoc = frappe.get_doc("Quotation", quotation[0].name)
		# //// Neoffice — a cart left open overnight kept yesterday's transaction_date, and
		# //// ERPNext then refused the invoice with "Due Date cannot be before Posting Date"
		# //// (f241c2d9c0, 2025-12-12).
		# Update transaction date if necessary
		from frappe.utils import today
		if qdoc.transaction_date != today():
			qdoc.transaction_date = today()
	else:
		company = frappe.db.get_single_value("Webshop Settings", "company")
		# //// Neoffice — same reason for a freshly created cart.
		from frappe.utils import today
		qdoc = frappe.get_doc(
			{
				"doctype": "Quotation",
				"naming_series": get_shopping_cart_settings().quotation_series or "QTN-CART-",
				"quotation_to": party.doctype,
				"company": company,
				"order_type": "Shopping Cart",
				"status": "Draft",
				"docstatus": 0,
				"__islocal": 1,
				"party_name": party.name,
				# //// Neoffice — a cart created today must carry today's date, or ERPNext refuses the
				# //// invoice later with "Due Date cannot be before Posting Date" (f241c2d9c0,
				# //// 2025-12-12).
				"transaction_date": today()
			}
		)

		# //// Neoffice — upstream resolves the contact by `email_id == session user`, which
		# //// fails whenever the customer's contact carries a different primary e-mail (a
		# //// company account, an address changed since). We look for ANY contact linked to
		# //// the Customer, preferring the primary one, and create one if there is none —
		# //// without a contact the quotation cannot be turned into an invoice (912b84dbf6,
		# //// 2025-06-25 "Fix bug contact, shipping rules and image mobile").
		# //// Neoffice (16) — the address is `email` (get_email_address, upstream 16): the user ID is no longer it
		# Get contact that belongs to this customer
		contact_person = None
		if party.name:
			# Try to find a contact linked to this customer with ANY email
			# (not just the session user's email, as the contact might have a different primary email)
			contact_person = frappe.db.sql("""
				SELECT c.name 
				FROM `tabContact` c
				JOIN `tabDynamic Link` dl ON dl.parent = c.name
				WHERE dl.link_doctype = %s 
				AND dl.link_name = %s
				AND dl.parenttype = 'Contact'
				ORDER BY c.is_primary_contact DESC, c.creation ASC
				LIMIT 1
			""", (party.doctype, party.name), as_dict=True)
			
			if contact_person:
				qdoc.contact_person = contact_person[0].name
			else:
				# If no contact exists for this customer, try to create one
				try:
					contact = frappe.new_doc("Contact")
					contact.first_name = frappe.db.get_value("User", frappe.session.user, "first_name") or (email or frappe.session.user).split("@")[0]
					contact.append("links", {
						"link_doctype": party.doctype,
						"link_name": party.name
					})
					contact.append("email_ids", {
						"email_id": email,
						"is_primary": 1
					})
					contact.flags.ignore_permissions = True
					contact.insert()
					qdoc.contact_person = contact.name
				except Exception:
					# If contact creation fails, leave contact_person as None
					qdoc.contact_person = None
		
		qdoc.contact_email = email

		qdoc.flags.ignore_permissions = True
		# //// Neoffice — #277: set_missing_values prices every row through get_item_details,
		# //// which upstream now guards on the session user's Item read. Not saved here.
		with shop_rights():
			qdoc.run_method("set_missing_values")
			apply_cart_settings(party, qdoc)

	return qdoc

# //// Neoffice — blank-line/whitespace only above; the body below adds the currency
# //// default (see next marker).
@frappe.whitelist()
def update_party(fullname, company_name=None, mobile_no=None, phone=None):
	party = get_party()
	# //// Neoffice — no Customer to update (Administrator, neoffice-maintenance#1763): refuse, not an AttributeError.
	if not party:
		frappe.throw(_("No customer account found"), frappe.PermissionError)

	party.customer_name = company_name or fullname
	party.customer_type = "Company" if company_name else "Individual"
	
	# //// Neoffice — added. A Customer created from the shop had no default_currency, and
	# //// ERPNext then priced its cart in the wrong currency on a multi-currency company
	# //// (a0c1c321dc, 2026-08-03 — Webshop Settings carries no currency field, so the
	# //// company's is used).
	# Make sure default_currency is set
	if not party.get("default_currency"):
		from webshop.webshop.doctype.webshop_settings.webshop_settings import get_shopping_cart_settings
		cart_settings = get_shopping_cart_settings()
		if cart_settings.company:
			party.default_currency = frappe.get_cached_value("Company", cart_settings.company, "default_currency")

	contact_name = frappe.db.get_value("Contact", {"email_id": get_email_address()})
	contact = frappe.get_doc("Contact", contact_name)
	# //// Neoffice — see get_contact_of_their_own().
	contact = get_contact_of_their_own(contact, party.name)
	contact.first_name = fullname
	contact.last_name = None
	contact.customer_name = party.customer_name
	contact.mobile_no = mobile_no
	contact.phone = phone
	contact.flags.ignore_permissions = True
	contact.save()

	party_doc = frappe.get_doc(party.as_dict())
	party_doc.flags.ignore_permissions = True
	party_doc.save()

	qdoc = _get_cart_quotation(party)
	if not qdoc.get("__islocal"):
		qdoc.customer_name = company_name or fullname
		qdoc.flags.ignore_permissions = True
		# //// Neoffice — the party details are read with the shop's rights, as upstream does (a355cdad44: set_missing_lead_customer_details
		# //// runs as the system) but through shop_rights() (#277), and not inside the save below: save_as_shop must see the
		# //// customer's own session, or it would not hand the cart back to them as owner.
		with shop_rights():
			qdoc.run_method("set_missing_lead_customer_details")
		# //// Neoffice — save_as_shop, not a plain save (#277): validate prices every line, and upstream v15.123.0 reads the Item there on the SESSION user (41effcf754), which a portal customer or a visitor may not
		save_as_shop(qdoc)

def apply_cart_settings(party=None, quotation=None):
	if not party:
		party = get_party()
	if not quotation:
		quotation = _get_cart_quotation(party)

	# //// Neoffice — see _get_cart_quotation: a cart older than a day must be re-dated
	# //// before ERPNext prices it (f241c2d9c0, 2025-12-12).
	# Update transaction date if necessary
	from frappe.utils import today
	if quotation.transaction_date != today():
		quotation.transaction_date = today()

	# Ensure required fields are set to avoid NoneType errors
	if not quotation.conversion_rate:
		quotation.conversion_rate = 1
	if not quotation.plc_conversion_rate:
		quotation.plc_conversion_rate = 1
	
	# Initialize totals if they are None
	if quotation.total is None:
		quotation.total = 0
	if quotation.grand_total is None:
		quotation.grand_total = 0
	if quotation.base_grand_total is None:
		quotation.base_grand_total = 0
	if quotation.rounded_total is None:
		quotation.rounded_total = 0
	if quotation.base_rounded_total is None:
		quotation.base_rounded_total = 0

	# //// Neoffice — read once here, the amounts above are defaulted first.
	cart_settings = frappe.get_cached_doc("Webshop Settings")

	# //// Neoffice — not wrapped in upstream's system_permissions() (a355cdad44): every caller of apply_cart_settings
	# //// already runs it under shop_rights() (#277), see the marker at the top of this file.
	set_price_list_and_rate(quotation, cart_settings)

	# //// Neoffice — added. The country can change between two calls (the buyer edits the
	# //// address); leaving a rule that does not serve the new country made
	# //// calculate_taxes_and_totals throw in the middle of the checkout (6d4eca593f,
	# //// 2025-12-12).
	# Validate shipping rule before calculating taxes
	# If the current shipping rule is not valid for the shipping address country, clear it
	if quotation.shipping_rule and quotation.shipping_address_name:
		shipping_country = frappe.db.get_value("Address", quotation.shipping_address_name, "country")
		if shipping_country and not _is_shipping_rule_valid_for_country(quotation.shipping_rule, shipping_country):
			quotation.shipping_rule = None

	# //// Neoffice — nor one the ERP cannot compute: this very calculation would fail, and the cart with it.
	if quotation.shipping_rule and not can_price_shipping_rule(quotation.shipping_rule, quotation):
		quotation.shipping_rule = None

	quotation.run_method("calculate_taxes_and_totals")

	set_taxes(quotation, cart_settings)
	
	# //// Neoffice — points spent are booked as a negative charge line; it has to be
	# //// (re)applied after set_taxes, which rebuilds the tax table (3bc2d836f1,
	# //// 2025-02-11).
	apply_loyalty_points_tax(quotation)

	# //// Neoffice — added: the shop's terms are attached to every cart so they appear on
	# //// the order and the invoice (71dffb7b45, 2025-06-26 "add cgv terms and conditions
	# //// support").
	# Set terms and conditions from Webshop Settings if it's a new quotation
	if cart_settings.quotation_terms:
		quotation_terms = cart_settings.quotation_terms
		quotation.tc_name = quotation_terms
		quotation.terms = frappe.db.get_value("Terms and Conditions", quotation_terms, "terms")

	# //// Neoffice — moved to the END of apply_cart_settings (upstream calls it before the
	# //// taxes). The rule's charge is itself a tax line, so applying it first had it
	# //// wiped by set_taxes.
	_apply_shipping_rule(party, quotation, cart_settings)

def set_price_list_and_rate(quotation, cart_settings):
	"""set price list based on billing territory"""

	_set_price_list(cart_settings, quotation)

	# reset values
	quotation.price_list_currency = quotation.currency = quotation.plc_conversion_rate = (
		quotation.conversion_rate
	) = None
	for item in quotation.get("items"):
		# //// Neoffice — upstream blanks every rate and refetches from the price list. A gift
		# //// card has no price list entry — its rate IS the face value chosen by the buyer,
		# //// kept in gift_card_data — so it is skipped here; without this the card fell to
		# //// zero on the next cart save (3bc2d836f1, 2025-02-11; 0b07bf847e, 2025-07-01).
		is_gift_card = is_gift_card_item(item.item_code)
		# Skip price update for gift cards
		if is_gift_card:
			if item.gift_card_data:
				# Convert gift_card_data from JSON if necessary
				if isinstance(item.gift_card_data, str):
					try:
						item.gift_card_data = frappe.parse_json(item.gift_card_data)
					except Exception as e:
						frappe.log_error(f"Error parsing JSON:", e)
						continue
				# Restore prices from gift_card_data
				# //// Neoffice — never below zero: a line saved before update_cart checked its amount may hold anything
				if isinstance(item.gift_card_data, dict):
					item.price_list_rate = max(flt(item.gift_card_data.get("price_list_rate")), 0)
					item.rate = max(flt(item.gift_card_data.get("rate")), 0)
			continue

		item.price_list_rate = item.discount_percentage = item.rate = item.amount = None

	# Refetch values
	quotation.run_method("set_price_list_and_item_details")

	if hasattr(frappe.local, "cookie_manager"):
		# set it in cookies for using in product page
		frappe.local.cookie_manager.set_cookie("selling_price_list", quotation.selling_price_list)

# //// Neoffice — upstream picks the price list from the customer, then the shop
# //// default. On a bench serving several shops the site being browsed comes first:
# //// a professional site with its own price list was billing the standard tariff
# //// (705e78792f, 2026-08-28 "le panier facturait le tarif standard sur un site a
# //// tarif propre"). The quotation is passed in so a saved cart keeps the list it
# //// was priced with.
def _set_price_list(cart_settings, quotation=None):
	"""Set price list based on the site being browsed, the customer, or the default"""
	from erpnext.accounts.party import get_default_price_list

	# //// Neoffice — get_party() answers None for Administrator (neoffice-maintenance#1763), and for a
	# //// signed-in user whose Customer is gone: the list then comes from the site or the shop below, as
	# //// for a visitor. Upstream dereferenced it and every product page was a 500 for the desk account.
	party_name = quotation.get("party_name") if quotation else (get_party() or {}).get("name")
	selling_price_list = None

	# //// Neoffice multi-site — the price list of the SITE wins.
	# ////
	# //// The catalogue and the product page already price against the resolved
	# //// Website Profile (product_data_engine/query.py shadows
	# //// settings.price_list the same way). The cart did not: it went straight to
	# //// the customer default, then Webshop Settings.
	# ////
	# //// So on the B2B domain a customer saw 199.00 in the listing, 199.00 on the
	# //// product page — and their cart charged 549.00, the standard rate.
	# //// Measured on osiris with item 6882C006. A shop that shows one price and
	# //// bills another is the one defect a webshop cannot have.
	# ////
	# //// Only sites that actually define a price list are affected; everywhere
	# //// else the historical order below is untouched.
	profile = getattr(frappe.local, "website_profile_doc", None)
	if profile and profile.get("price_list"):
		selling_price_list = profile["price_list"]

	# Check if default customer price list exists
	if not selling_price_list and party_name and frappe.db.exists("Customer", party_name):
		# //// Neoffice — the cached document: a listing asks this once per card, and the whole
		# //// Customer with its child tables was read from the database twelve times a page
		# //// (#691 lot 5, 2026-09-25). A saved Customer leaves the cache.
		selling_price_list = get_default_price_list(
			frappe.get_cached_doc("Customer", party_name)
		)

	# Check default price list in shopping cart
	if not selling_price_list:
		selling_price_list = cart_settings.price_list

	if quotation:
		quotation.selling_price_list = selling_price_list

	return selling_price_list

# //// Neoffice — added function, see set_taxes (upstream webshop b2b697361d, 2026-09-15).
def tax_builder(quotation):
	"""What builds the tax table of `quotation`: erpnext's TaxService when its version has one, else the document."""
	try:
		from erpnext.accounts.services.taxes import TaxService
	except ImportError:
		return quotation
	return TaxService(quotation)


def set_taxes(quotation, cart_settings):
	"""set taxes based on billing territory"""
	from erpnext.accounts.party import set_taxes

	customer_group = frappe.db.get_value("Customer", quotation.party_name, "customer_group")

	quotation.taxes_and_charges = set_taxes(
		quotation.party_name,
		"Customer",
		quotation.transaction_date,
		quotation.company,
		customer_group=customer_group,
		supplier_group=None,
		tax_category=quotation.tax_category,
		billing_address=quotation.customer_address,
		shipping_address=quotation.shipping_address_name,
		use_for_shopping_cart=1,
	)
	#
	# 	# clear table
	quotation.set("taxes", [])

	# append taxes
	# //// Neoffice — erpnext moved the tax-table builders off the document onto a TaxService (upstream
	# //// webshop b2b697361d, 2026-09-15). The fleet's erpnext has no such service yet (#138): use it when it
	# //// exists and the document's own methods otherwise, so the cart holds on both sides of that merge.
	taxes = tax_builder(quotation)
	taxes.append_taxes_from_master()
	taxes.append_taxes_from_item_tax_template()
	
# //// Neoffice — added function. ERPNext books loyalty redemption on the invoice only;
# //// the cart has to show the discount before there is an invoice, so the points are
# //// carried as a charge line flagged is_loyalty_points_reduction, re-indexed so
# //// ERPNext's own tax ordering stays valid (3bc2d836f1, 2025-02-11).
# //// Re-indented with tabs: the function came in with four-space indentation while
# //// cart.py — upstream included — is tab-indented, so every diff of it fought the
# //// file. Whitespace only, no behaviour change.
# //// The expense account is checked before the charge row is built: see the marker
# //// inside the function.
def apply_loyalty_points_tax(quotation):
	"""Add tax line for loyalty points if necessary"""
	if quotation.loyalty_points and quotation.loyalty_amount:
		# Check if loyalty points tax line exists
		has_loyalty_tax = False
		loyalty_tax_idx = None
		
		for i, tax in enumerate(quotation.taxes):
			if tax.is_loyalty_points_reduction:
				has_loyalty_tax = True
				tax.tax_amount = -quotation.loyalty_amount
				loyalty_tax_idx = i
				break
		
		# If tax line does not exist, add it manually at the end
		if not has_loyalty_tax:
			loyalty_program = frappe.db.get_value("Customer", quotation.party_name, "loyalty_program")
			if loyalty_program:
				loyalty_program_doc = frappe.get_doc("Loyalty Program", loyalty_program)

				# //// Neoffice — guard added. expense_account is optional on Loyalty Program but
				# //// account_head is mandatory on Sales Taxes and Charges, so a programme without
				# //// one produced a charge row with an empty account: the cart then died on
				# //// "Account Head is mandatory", which names neither the loyalty programme nor
				# //// the setting to fix. Stopping here rather than skipping the row is deliberate
				# //// — both callers reach this line with points ALREADY spent (apply_loyalty_points
				# //// has written the Loyalty Point Entry, apply_cart_settings replays the row on an
				# //// existing cart), so dropping it silently would take the discount off the totals
				# //// while the buyer's points stay burnt.
				if not loyalty_program_doc.expense_account:
					frappe.throw(
						_("Loyalty Program {0} has no expense account").format(loyalty_program)
					)

				# Calculate the correct idx value (should be the next available index)
				max_idx = 0
				for tax in quotation.taxes:
					if tax.idx > max_idx:
						max_idx = tax.idx
				
				next_idx = max_idx + 1
				
				# Add the loyalty tax with the correct idx value
				quotation.append("taxes", {
					"idx": next_idx,
					"charge_type": "Actual",
					# //// Neoffice — translated: this description is printed on the cart, the
					# //// order and the invoice.
					"description": _("Loyalty program"),
					"account_head": loyalty_program_doc.expense_account,
					"cost_center": loyalty_program_doc.cost_center,
					"tax_amount": -quotation.loyalty_amount,
					"is_loyalty_points_reduction": 1
				})
		
		# Ensure sequential idx values after modifications
		quotation.taxes.sort(key=lambda x: x.idx)
		for i, tax in enumerate(quotation.taxes):
			tax.idx = i + 1
				
# //// Neoffice — added function (neoffice-maintenance#1763, #2450): who the cart never makes a Customer for.
def is_desk_account(user):
	"""Administrator or a System User: staff, never made a shop Customer by the cart."""
	return user == "Administrator" or frappe.db.get_value("User", user, "user_type") == "System User"


# //// Neoffice — added function (neoffice-maintenance#2562), see the contact lookup of get_party().
def _party_link_of(contact, user):
	"""The contact's link to a Customer, else to a Supplier; None when it names neither."""
	links = [link for link in contact.get("links") or [] if link.link_name]
	customers = [link for link in links if link.link_doctype == "Customer"]
	# //// Neoffice — see is_taken_off(). Taken off a company that also sells to us, they are not given its purchases: the
	# //// contact is a buyer's as soon as it names a customer.
	if customers:
		return next((link for link in customers if not is_taken_off(link.link_name, user)), None)
	return next((link for link in links if link.link_doctype == "Supplier"), None)


# //// Neoffice — added function. The checkout writes the buyer's name, address and phone on the contact found by their
# //// address. The one of a customer that took them off is that customer's: with another address on it, it no longer said who
# //// was taken off, and let them in again by the new one.
def get_contact_of_their_own(contact, customer):
	"""This contact, unless it names a customer the buyer was taken off: then another of theirs, else a new one."""
	user = frappe.session.user

	def is_left(name):
		link = {"parenttype": "Contact", "parent": name, "link_doctype": "Customer"}
		return any(is_taken_off(row, user) for row in frappe.get_all("Dynamic Link", filters=link, pluck="link_name"))

	if contact.is_new() or not is_left(contact.name):
		return contact
	email = frappe.db.get_value("User", user, "email") or user
	theirs = {"parenttype": "Contact", "email_id": ["in", [user, email]]}
	by_address = frappe.get_all("Contact Email", filters=theirs, pluck="parent")
	# Theirs still, once they typed another address at the checkout
	for name in by_address + frappe.get_all("Contact", filters={"user": user}, pluck="name"):
		if not is_left(name):
			theirs_still = frappe.get_doc("Contact", name)
			# //// Neoffice — found by its address only, it has no user yet: once the buyer types another address it
			# //// would be found by neither, and each checkout would write one more contact. The caller saves it.
			theirs_still.user = user
			return theirs_still
	own = frappe.new_doc("Contact")
	own.user = user
	own.append("email_ids", {"email_id": email, "is_primary": 1})
	own.append("links", {"link_doctype": "Customer", "link_name": customer})
	return own


# //// Neoffice — neoffice_theme/users.py writes on the Customer who was taken off its portal users, one address per line.
# //// Their contact still names that customer, and the shop finds a customer by the contact in several places.
def is_taken_off(customer, user):
	field = "neo_portal_taken_back"
	if not frappe.get_meta("Customer").has_field(field):
		return False
	taken_off = (frappe.db.get_value("Customer", customer, field) or "").splitlines()
	if not taken_off or user.strip().lower() in taken_off:
		return bool(taken_off)
	# //// Neoffice — nor do they come back by another address of the same contact: the theme, which writes the field,
	# //// knows the person.
	if "neoffice_theme" not in frappe.get_installed_apps():
		return False
	from neoffice_theme.users import portal_access_taken_back

	return portal_access_taken_back(customer, user)


def get_own_customer(customer, user):
	"""The customer a contact or an e-mail names, or the one they are a portal user of when they were taken off it."""
	if customer and is_taken_off(customer, user):
		return frappe.db.get_value("Portal User", {"user": user, "parenttype": "Customer"}, "parent")
	return customer


# //// Neoffice — added function, see where get_party() gives the buyer the addresses of their customer.
def _get_parties_of_the_buyer(party, user):
	"""The customers and the suppliers whose addresses are the buyer's to change, and what they were, as (doctype, name)."""
	rows = frappe.get_all("Portal User", filters={"user": user}, fields=["parenttype", "parent"])
	parties = {(party.doctype, party.name)} | {(row.parenttype, row.parent) for row in rows}
	# //// The customers of their contact too, but for the ones that took them off: the theme knows them all
	if "neoffice_theme" in frappe.get_installed_apps():
		from neoffice_theme.booking.recognition import customers_of_account

		customers = customers_of_account(user)
	else:
		link = {"parenttype": "Contact", "parent": get_contact_name(user) or "", "link_doctype": "Customer"}
		contact_customers = frappe.get_all("Dynamic Link", filters=link, pluck="link_name")
		customers = [customer for customer in contact_customers if not is_taken_off(customer, user)]
	parties |= {("Customer", customer) for customer in customers}
	# ERPNext leaves on the address the lead, the opportunity or the prospect that the customer was
	was = {"Lead": "lead_name", "Opportunity": "opportunity_name", "Prospect": "prospect_name"}
	filters = {"name": ["in", [name for doctype, name in parties if doctype == "Customer"]]}
	for customer in frappe.get_all("Customer", filters=filters, fields=list(was.values())):
		parties |= {(doctype, customer[field]) for doctype, field in was.items() if customer[field]}
	return parties


# //// Neoffice — added function, see above.
def _names_somebody_else(address, theirs):
	"""Whether this address is also of a party that is not the buyer's: another customer, a supplier, our own company."""
	links = frappe.get_all(
		"Dynamic Link", filters={"parenttype": "Address", "parent": address}, fields=["link_doctype", "link_name"]
	)
	return any((link.link_doctype, link.link_name) not in theirs for link in links)


def get_party(user=None, ignore_permissions=False):
	"""Return the customer (Customer) for the current user"""
	if not user:
		user = frappe.session.user

	# //// Neoffice — added. Upstream has no notion of a guest party. When
	# //// enable_guest_cart is on, the shop's configured guest_customer stands in, so the
	# //// cart, the taxes and the shipping rules work exactly as for a signed-in buyer
	# //// (3bc2d836f1, 2025-02-11). Returns None — never a real Customer — when the shop
	# //// does not allow guest carts (04fab0f907, 2026-08-28: a professional site refuses
	# //// an anonymous order).
	if user == "Guest":
		# Check if guest cart is enabled
		if frappe.db.get_single_value("Webshop Settings", "enable_guest_cart"):
			guest_customer = frappe.db.get_single_value("Webshop Settings", "guest_customer")
			if guest_customer:
				# Create a compatible object with the rest of the code
				return frappe._dict({
					"name": guest_customer,
					"customer_group": frappe.db.get_value("Customer", guest_customer, "customer_group")
				})
		return None

	# //// Neoffice — Administrator is the built-in superuser, never a shopper. Without this the
	# //// create-customer branch below mints a Customer named get_fullname("Administrator") ==
	# //// "Administrator" the first time the desk user touches the cart, plus a Portal User row to
	# //// match, polluting every instance's customer list (neoffice-maintenance#1763). A signed-in
	# //// user with no Customer gets an empty, well-shaped cart; _set_price_list() and update_party()
	# //// were made to accept None too, and update_cart() refuses Administrator with a reason.
	if user == "Administrator":
		return None

	# //// Neoffice — added, and it is the FIRST lookup on purpose. Upstream resolves the
	# //// party through the Contact, which picks the wrong Customer whenever a person is
	# //// a contact of several (a company and their own account): the buyer then saw
	# //// someone else's cart. Portal User is the authoritative link (0ef0381e9c,
	# //// 2025-11-25).
	# Check if the user already exists as a Portal User
	# This is the MOST RELIABLE way to find the correct customer
	existing_customers = frappe.db.sql("""
		SELECT parent 
		FROM `tabPortal User` 
		WHERE user = %s 
		AND parenttype = 'Customer'
		ORDER BY creation ASC
		LIMIT 1
	""", user, as_dict=True)
	
	if existing_customers:
		customer_name = existing_customers[0].parent
		# Verify the customer still exists and is not disabled
		if frappe.db.exists("Customer", {"name": customer_name, "disabled": 0}):
			if ignore_permissions:
				return frappe.get_cached_doc("Customer", customer_name)
			return frappe.get_doc("Customer", customer_name)

	# //// Neoffice — a desk account (a System User: staff, the demo's own account) is a buyer only through the
	# //// link made by hand above (the Customer's Portal Users), never through the guesses below. They match the
	# //// account's e-mail on contacts: the company's generic address, typed in the records of real customers,
	# //// attached a staff account to the portal of one of them, and its cart then ran in that customer's name
	# //// (neoffice-maintenance#2450). Nor is it made a shop Customer, for the reason given for Administrator above:
	# //// browsing the shop minted a Customer named after the account (« admin » on the demo, first in every
	# //// customer list and in the films of the guided tours), a Portal User row and the Customer role.
	if is_desk_account(user):
		return None

	# Try to find via Contact
	# //// Neoffice (16) — by the user's e-mail, as upstream 16 does
	email = get_email_address(user)
	contact_name = get_contact_name(email)
	party = None

	if contact_name:
		# //// Neoffice — ignore_permissions is a caller-supplied flag (added with the
		# //// multi-warehouse and follow-up jobs, which run without a session). The cached
		# //// read is only taken on that path; a web request still goes through get_doc and
		# //// its permission check.
		contact = frappe.get_cached_doc("Contact", contact_name) if ignore_permissions else frappe.get_doc("Contact", contact_name)
		# //// Neoffice — upstream takes contact.links[0] whatever its type. A contact is also linked to records that
		# //// are no buyer (the Helpdesk mirror's HD Customer, a Company, a Sales Partner), and the first of them
		# //// became the cart's party: a staff account whose contact was linked to its HD Customer got a cart and an
		# //// accepted update_cart, which the desk-account rule (then further down) never reached (neoffice-maintenance#2562).
		# //// Only a Customer link is a buyer, else a Supplier (the portal party upstream also serves); a contact
		# //// linked to nothing else leaves the party to the lookups below.
		link = _party_link_of(contact, user)
		if link:
			party_doctype = link.link_doctype
			party = link.link_name

	# //// Neoffice — third fallback: a Contact whose e-mail matches but which is not
	# //// linked to the session user. Without it, a customer whose portal user was
	# //// created after their contact had no party at all and could not check out
	# //// (0ef0381e9c, 2025-11-25).
	# Try another method: search for customer by email in contact
	if not party:
		# Search for customer with matching email
		customer_via_email = frappe.db.sql("""
			SELECT DISTINCT dl.link_name
			FROM `tabContact` c
			JOIN `tabContact Email` ce ON ce.parent = c.name
			JOIN `tabDynamic Link` dl ON dl.parent = c.name
			WHERE ce.email_id = %s
			AND dl.link_doctype = 'Customer'
			AND dl.parenttype = 'Contact'
			ORDER BY c.creation ASC
			LIMIT 1
		""", email, as_dict=True)  # //// Neoffice (16) — the e-mail, not the user ID
		
		if customer_via_email:
			party_doctype = "Customer"
			party = customer_via_email[0].link_name

	# //// Neoffice — a buyer the merchant took off the customer's portal users is no buyer of it any more, though its contact
	# //// still names them: they kept its prices and its addresses here. They get a customer of their own below.
	if party and party_doctype == "Customer" and is_taken_off(party, user):
		party = None

	cart_settings = frappe.get_cached_doc("Webshop Settings")

	debtors_account = ""

	if cart_settings.enable_checkout:
		debtors_account = get_debtors_account(cart_settings)

	if party:
		# //// Neoffice — same caller-supplied flag as above; the web path is unchanged.
		doc = frappe.get_cached_doc(party_doctype, party) if ignore_permissions else frappe.get_doc(party_doctype, party)
		if doc.doctype in ["Customer", "Supplier"]:
			if not frappe.db.exists("Portal User", {"parent": doc.name, "user": user}):
				doc.append("portal_users", {"user": user})
				doc.flags.ignore_permissions = True
				doc.flags.ignore_mandatory = True
				doc.save()

			# //// Neoffice — added. Frappe's Address permissions are owner-based for a Website
			# //// User: an address created by the shop under another owner was invisible to the
			# //// customer it belongs to, and the checkout showed an empty address book
			# //// (4c9773bf93, 2026-01-03).
			# Update address ownership if needed
			addresses = frappe.get_all("Dynamic Link", 
				filters={
					"link_doctype": "Customer",
					"link_name": doc.name,
					"parenttype": "Address"
				},
				fields=["parent"]
			)
			
			addresses_updated = []
			theirs = None  # //// Neoffice — asked once, and only when an address is not the buyer's yet
			for addr in addresses:
				current_owner = frappe.db.get_value('Address', addr.parent, 'owner')
				# //// Neoffice — the owner may change and delete the address by the API: one that is also of somebody else
				# //// stays to whoever made it, or the first buyer who came decided where the other customer is delivered.
				# //// The cart reads and offers it all the same, by its link to the customer.
				if current_owner != user:
					theirs = theirs or _get_parties_of_the_buyer(doc, user)
				if current_owner != user and not _names_somebody_else(addr.parent, theirs):
					frappe.db.sql("""
						UPDATE `tabAddress` 
						SET `owner` = %s, `modified_by` = %s 
						WHERE name = %s
					""", (user, user, addr.parent))
					addresses_updated.append(addr.parent)

			if addresses_updated:
				frappe.db.commit()

		return doc

	# //// Neoffice — upstream: `elif not frappe.db.exists("Portal User", ...)`, chained to
	# //// the contact lookup. Made a separate `if` so that the three lookups above all get
	# //// a chance before a SECOND customer is created for the same person — the
	# //// duplicate-customer bug (0ef0381e9c, 2025-11-25).
	# //// Neoffice — a desk account never reaches this point (see the Portal User lookup above): only a Website
	# //// User gets a Customer made (neoffice-maintenance#2450).

	# Only create new customer if we really can't find one
	if not frappe.db.exists("Portal User", {"user": user}):
		if not cart_settings.enabled:
			frappe.local.flags.redirect_location = "/contact"
			raise frappe.Redirect
		customer = frappe.new_doc("Customer")
		# //// Neoffice — added block, down to customer.update below. ▼▼▼ Upstream creates the
		# //// Customer from get_fullname() alone. We also: split a one-word full name into
		# //// first/last (ERPNext refuses a customer with an empty last name on some
		# //// settings), prepare the primary contact, grant the Customer role — without it the
		# //// buyer cannot read their own orders in the portal — and read the company's
		# //// default currency. The TimestampMismatchError retry is real: the same request can
		# //// save the User twice (0ef0381e9c / 74403819fc, 2025-11). ▲▲▲
		user_doc = frappe.get_doc("User", user)
		fullname = get_fullname(user)
		# If user has no last_name, try to deduce it
		if not user_doc.last_name:
			fullname_parts = fullname.split(' ', 1)  # Split into two parts at the first space
			user_doc.first_name = fullname_parts[0]
			user_doc.last_name = fullname_parts[1] if len(fullname_parts) > 1 else ""
			# //// Neoffice — ignore_permissions, like every other write of this block
			# //// (the roles save below, the Customer insert, the Contact insert).
			# //// get_party() runs AS THE SHOPPER, a Website User with no write right on
			# //// User: without it, the first product page opened by a customer whose
			# //// account has no last_name died on PermissionError. Upstream never had
			# //// the problem because it does not touch the User doc here at all.
			user_doc.save(ignore_permissions=True)
		
		# Create contact with user information only if email is valid
		contact = None
		if email and "@" in email:
			try:
				contact = frappe.new_doc("Contact")
				contact.update({
					"first_name": user_doc.first_name or "",
					"last_name": user_doc.last_name or "",
					"full_name": fullname or "",
					"email_id": email,
					"user": user,
					"is_primary_contact": 1,
					"is_billing_contact": 1,
					"email_ids": [{
						"email_id": email,
						"is_primary": 1
					}]
				})
			except Exception as e:
				frappe.log_error("Shopping Cart Contact Preparation Error", f"Error preparing contact for {user}: {str(e)}")
		
		# Add Customer role directly to the roles table
		if not any(r.role == "Customer" for r in user_doc.roles):
			try:
				user_doc.append('roles', {
					'doctype': 'Has Role',
					'role': 'Customer',
					'parenttype': 'User',
					'parent': user,
					'parentfield': 'roles'
				})
				user_doc.save(ignore_permissions=True)
			except frappe.TimestampMismatchError:
				user_doc.reload()
				if not any(r.role == "Customer" for r in user_doc.roles):
					user_doc.append('roles', {
						'doctype': 'Has Role',
						'role': 'Customer',
						'parenttype': 'User',
						'parent': user,
						'parentfield': 'roles'
					})
					user_doc.save(ignore_permissions=True)
		
		# Get company default currency
		company_currency = None
		if cart_settings.company:
			company_currency = frappe.get_cached_value("Company", cart_settings.company, "default_currency")

		customer.update(
			{
				# //// Neoffice — upstream uses get_fullname(), which returns the e-mail when the User
				# //// has no name, so shops ended up with customers named "jane@example.com".
				"customer_name": f"{user_doc.first_name} {user_doc.last_name}".strip(),
				"customer_type": "Individual",
				"customer_group": get_shopping_cart_settings().default_customer_group,
				"territory": get_root_of("Territory"),
				# //// Neoffice — see above: without it a multi-currency company priced the cart wrong.
				"default_currency": company_currency
			}
		)

		customer.append("portal_users", {"user": user})

		if debtors_account:
			customer.update({"accounts": [{"company": cart_settings.company, "account": debtors_account}]})

		customer.flags.ignore_mandatory = True
		# //// Neoffice — upstream inserts the customer and the contact bare. Wrapped because
		# //// the insert can legitimately fail (a mandatory custom field on Customer added by
		# //// another app): the buyer then falls back to the shop's guest_customer and keeps
		# //// shopping instead of meeting a traceback. Errors are logged with the two-argument
		# //// form (title, message).
		try:
			customer.insert(ignore_permissions=True)

			# Only create a contact when the e-mail is a valid one
			if email and "@" in email:
				contact = frappe.new_doc("Contact")
				contact.update({
					"first_name": user_doc.first_name or "",
					"last_name": user_doc.last_name or "",
					"is_primary_contact": 1,
					"is_billing_contact": 1,
					"email_ids": [{"email_id": email, "is_primary": 1}]
				})
				contact.append("links", dict(link_doctype="Customer", link_name=customer.name))
				contact.flags.ignore_mandatory = True
				try:
					contact.insert(ignore_permissions=True)
					# Update customer with primary contact reference
					customer.customer_primary_contact = contact.name
					customer.save(ignore_permissions=True)
				except Exception as contact_error:
					frappe.log_error("Shopping Cart Contact Creation Error", f"Error inserting contact for {user}: {str(contact_error)}")
		except Exception as e:
			frappe.log_error("Shopping Cart Customer Creation Error", f"Error inserting automatic Customer/Contact for {user}: {str(e)}")
			# In case of failure, try to find an existing client linked to the guest_customer
			if cart_settings.guest_customer:
				return frappe._dict({
					"name": cart_settings.guest_customer,
					"customer_group": frappe.db.get_value("Customer", cart_settings.guest_customer, "customer_group")
				})

		return customer
	else:
		customer = frappe.db.get_value("Portal User", {"user": user}, ["parent"])

		if frappe.db.exists("Customer", customer):
			return frappe.get_doc("Customer", customer)

# //// Neoffice — the checkout of this fork configures its gateways in the `payment_methods` table. The single field
# //// `payment_gateway_account` is upstream's old way and stays empty on a shop configured by the table alone: the
# //// sign-in hook (utils/portal.py) and the creation of a customer asked for it all the same and refused every
# //// customer of such a shop, who then stayed on the login page (maintenance#1571). The first row that names a
# //// gateway account answers when the field is empty; nothing is changed for a shop that fills the field.
def gateway_account_of(cart_settings):
	if cart_settings.payment_gateway_account:
		return cart_settings.payment_gateway_account
	for row in cart_settings.get("payment_methods") or []:
		if row.get("payment_gateway_account"):
			return row.get("payment_gateway_account")
	return None


def get_debtors_account(cart_settings):
	# //// Neoffice — the field or, when it is empty, the table (see gateway_account_of above).
	gateway_account = gateway_account_of(cart_settings)
	if not gateway_account:
		frappe.throw(_("Payment Gateway Account not set"), _("Mandatory"))

	# //// Neoffice — the account found above, not the single field.
	payment_gateway_account_currency = frappe.get_doc("Payment Gateway Account", gateway_account).currency

	account_name = _("Debtors ({0})").format(payment_gateway_account_currency)

	debtors_account_name = get_account_name(
		"Receivable",
		"Asset",
		is_group=0,
		account_currency=payment_gateway_account_currency,
		company=cart_settings.company,
	)

	if not debtors_account_name:
		debtors_account = frappe.get_doc(
			{
				"doctype": "Account",
				"account_type": "Receivable",
				"root_type": "Asset",
				"is_group": 0,
				"parent_account": get_account_name(
					root_type="Asset", is_group=1, company=cart_settings.company
				),
				"account_name": account_name,
				"currency": payment_gateway_account_currency,
			}
		).insert(ignore_permissions=True)

		return debtors_account.name

	else:
		return debtors_account_name

# //// Neoffice — signature re-indented to tabs; the guest handling below is ours.
def get_address_docs(
	doctype=None,
	txt=None,
	filters=None,
	limit_start=0,
	limit_page_length=20,
	party=None,
):
	if not party:
		party = get_party()

	if not party:
		return []

	# //// Neoffice — added. For a guest the party is a plain dict (see get_party), which
	# //// has no .doctype/.name — upstream's filters raised an AttributeError on the very
	# //// first cart render of an anonymous visitor.
	# Handle guest customers
	if frappe.session.user == "Guest" and isinstance(party, dict):
		# For guests with a dict party, we need to handle it differently
		address_names = frappe.db.get_all(
			"Dynamic Link",
			fields=("parent"),
			filters=dict(
				parenttype="Address", link_doctype="Customer", link_name=party.get("name")
			),
		)
	else:
		# Normal flow for logged in users
		address_names = frappe.db.get_all(
			"Dynamic Link",
			fields=("parent"),
			filters=dict(
				parenttype="Address", link_doctype=party.doctype, link_name=party.name
			),
		)

	out = []

	for a in address_names:
		# //// Neoffice — added. get_address_display reads the Address; a Website User has no
		# //// permission on the addresses of the shop's guest customer, and one such address
		# //// made the whole cart page 403. An address the caller may not read is skipped,
		# //// not fatal.
		try:
			# For guests, we need to bypass permission checks
			if frappe.session.user == "Guest":
				address = frappe.get_doc("Address", a.parent)
				# Set flags to bypass permissions for display calculation
				address.flags.ignore_permissions = True
			else:
				address = frappe.get_doc("Address", a.parent)
			address.display = get_address_display(address.as_dict())
			out.append(address)
		except frappe.PermissionError:
			# Skip addresses that the user doesn't have permission to access
			continue

	return out


@frappe.whitelist()
def apply_shipping_rule(shipping_rule: str):  # permission-check: ok the session's own cart, a rule on offer
	# //// Neoffice — only a rule the shop offers (get_shipping_rules, get_shipping_methods): ERPNext's
	# //// ShippingRule.apply never reads `disabled`, so a rule withdrawn by the shop still applied by its name
	# //// (#2296).
	offered = {"name": shipping_rule, "disabled": 0, "shipping_rule_type": "Selling"}
	if not frappe.db.exists("Shipping Rule", offered):
		frappe.throw(_("This shipping method is not available."))

	# //// Neoffice — #277: the cart is read here and saved as the shop below, so the customer stays the owner of the quotation
	quotation = _get_cart_quotation()
	quotation.shipping_rule = shipping_rule

	# //// Neoffice — #277
	with shop_rights():
		apply_cart_settings(quotation=quotation)

	quotation.flags.ignore_permissions = True
	# //// Neoffice — #277: saved as the shop (upstream wraps quotation.save() in system_permissions)
	save_as_shop(quotation)

	# //// Neoffice — this answer goes to the browser: the public settings (_cart_settings)
	context = get_cart_quotation(quotation)
	context["cart_settings"] = public_settings(context["cart_settings"])
	return context

# //// Neoffice — added helper (6d4eca593f, 2025-12-12). Upstream never re-checks a
# //// rule against the address: the buyer picked "Swiss Post", then changed the
# //// country, and the order failed at the payment step with ERPNext's own error.
def _is_shipping_rule_valid_for_country(shipping_rule_name, country):
	"""Check if a shipping rule is valid for the given country"""
	if not shipping_rule_name or not country:
		return True

	# Check if the shipping rule has the country in its list
	sr_country = frappe.qb.DocType("Shipping Rule Country")
	query = (
		frappe.qb.from_(sr_country)
		.select(sr_country.country)
		.where(sr_country.parent == shipping_rule_name)
		.where(sr_country.country == country)
	)
	result = query.run()
	return len(result) > 0


# //// Neoffice — added. Our ERPNext refuses a weight or size rule when a unit has no conversion factor
# //// (it used to price the figure as it stood). Such a rule is neither offered nor left on a cart.
def can_price_shipping_rule(shipping_rule_name, quotation) -> bool:
	"""False when the ERP refuses to compute the rule for this cart. Its message is for the merchant: it
	goes to the Error Log, not to the buyer."""
	rule = frappe.get_cached_doc("Shipping Rule", shipping_rule_name)
	if rule.calculate_based_on != "Multiple Constraints":
		return True
	shown = len(frappe.local.message_log)
	try:
		rule.get_shipping_amount_from_multiple_constraints(quotation)
	except frappe.ValidationError:
		del frappe.local.message_log[shown:]
		frappe.log_error("Shipping rule could not be priced", frappe.get_traceback())
		return False
	return True


# //// Neoffice — rewritten. ▼▼▼ Upstream auto-selects the first applicable rule and
# //// applies it. Three differences:
# ////   · a cart made only of gift cards carries no shipping at all — a card is
# ////     e-mailed (3bc2d836f1, 2025-02-11);
# ////   · nothing is auto-selected: the buyer chooses at the checkout step, otherwise
# ////     the cart showed a shipping charge before an address was even known;
# ////   · a rule that raises "not within the range" (weight/value outside its bands)
# ////     is dropped and the cart keeps working, instead of 500-ing the page. Any
# ////     other exception is re-raised. ▲▲▲
def _apply_shipping_rule(party=None, quotation=None, cart_settings=None):
	# Check if all items are gift cards
	all_items_are_gift_cards = True
	for item in quotation.items:
		if not is_gift_card_item(item.item_code):
			all_items_are_gift_cards = False
			break
	
	# If all items are gift cards, remove shipping rule
	if all_items_are_gift_cards:
		quotation.shipping_rule = None
		quotation.run_method("calculate_taxes_and_totals")
		return

	# //// Neoffice — see the block above.
	# Don't auto-apply shipping rules on initial load
	# Let the user select them on checkout
	if not quotation.shipping_rule:
		# Just calculate totals without shipping
		# //// Neoffice — nothing is auto-selected: the buyer picks a shipping method at the
		# //// checkout step (see the block marker on _apply_shipping_rule above).
		quotation.run_method("calculate_taxes_and_totals")
		return

	# //// Neoffice — see the block above (a rule out of range must not break the cart).
	if quotation.shipping_rule:
		try:
			quotation.run_method("apply_shipping_rule")
			quotation.run_method("calculate_taxes_and_totals")
		except Exception as e:
			# If shipping rule fails (e.g., weight/value out of range), 
			# remove it and continue without shipping charges
			error_message = str(e)
			if "not within the range" in error_message or "Not Applicable" in error_message:
				quotation.shipping_rule = None
				quotation.run_method("calculate_taxes_and_totals")
			else:
				# Re-raise other types of errors
				raise

def get_applicable_shipping_rules(party=None, quotation=None):
	shipping_rules = get_shipping_rules(quotation)

	if shipping_rules:
		# we need this in sorted order as per the position of the rule in the settings page
		return [[rule, rule] for rule in shipping_rules]

# //// Neoffice — added helpers (no upstream equivalent), used by get_shipping_rules
# //// below to keep an inapplicable rule off the checkout. See the marker there.
def _get_cart_net_weight(quotation):
	"""Total net weight of the cart, in the company's weight unit."""
	total_weight = flt(quotation.get("total_net_weight"))
	if total_weight:
		return total_weight

	# //// total_net_weight is only filled once calculate_taxes_and_totals has run over
	# //// rows that carry a weight; a cart read straight from the database may have
	# //// neither, so the weight is rebuilt from the lines and, failing that, from the Item.
	for item in (quotation.get("items") or []):
		if item.get("total_weight"):
			total_weight += flt(item.total_weight)
			continue
		weight_per_unit = flt(item.get("weight_per_unit"))
		if not weight_per_unit and item.get("item_code"):
			weight_per_unit = flt(frappe.get_cached_value("Item", item.item_code, "weight_per_unit"))
		total_weight += weight_per_unit * flt(item.qty)

	return total_weight


# //// Neoffice — added helper (no upstream equivalent). See the marker in
# //// get_shipping_rules below.
def _shipping_rule_covers_cart(rule_name, quotation):
	"""Whether this cart falls inside one of the rule's condition bands."""
	try:
		rule = frappe.get_cached_doc("Shipping Rule", rule_name)

		# //// A fixed charge has no band: it always applies.
		if rule.calculate_based_on == "Fixed":
			return True

		# //// "Multiple Constraints" is our own ERPNext mode: the amount comes out of a 3D
		# //// packing pass (py3dbp) that is far too expensive to run once per rule while
		# //// merely listing them. The rule is offered and ShippingRule.apply() has the last
		# //// word — the same contract as before this filter existed.
		if rule.calculate_based_on == "Multiple Constraints":
			return True

		if rule.calculate_based_on == "Net Weight":
			value = _get_cart_net_weight(quotation)
		else:
			value = flt(quotation.get("base_net_total"))

		conditions = rule.get("conditions") or []
		if not conditions:
			# //// A Net Total / Net Weight rule with no band cannot price anything: ERPNext
			# //// throws "No conditions defined for the shipping rule" the moment it is applied.
			return False

		# //// Same comparison as ShippingRule.get_shipping_amount_from_rules(): an empty
		# //// to_value means "and above".
		for condition in conditions:
			if not condition.to_value or (flt(condition.from_value) <= flt(value) <= flt(condition.to_value)):
				return True

		return False
	except Exception:
		# //// Fail open, as before: a rule we cannot read is offered and apply() decides.
		frappe.log_error("Cart: could not check a shipping rule", frappe.get_traceback())
		return True


def get_shipping_rules(quotation=None, cart_settings=None):
	if not quotation:
		quotation = _get_cart_quotation()

	shipping_rules = []
	if quotation.shipping_address_name:
		country = frappe.db.get_value("Address", quotation.shipping_address_name, "country")
		if country:
			sr_country = frappe.qb.DocType("Shipping Rule Country")
			sr = frappe.qb.DocType("Shipping Rule")
			query = (
				frappe.qb.from_(sr_country)
				.join(sr)
				.on(sr.name == sr_country.parent)
				.select(sr.name)
				.distinct()
				.where(
					(sr_country.country == country)
					& (sr.disabled != 1)
					& (sr.shipping_rule_type == "Selling")
				)
			)
			result = query.run(as_list=True)
			# //// Neoffice — upstream returns every rule whose country list covers the shipping
			# //// address, applicable or not, so the buyer picked one at the checkout and only
			# //// found out at the payment step that it charges nothing / does not cover their
			# //// cart (6d4eca593f, 2025-12-12). ▼▼▼
			# //// The filter that commit meant to write never ran: `applicable` was hardcoded to
			# //// True and the conditions loop was a bare `pass`, so every rule came back and the
			# //// cart weight was computed for nothing. It is implemented for real here — a rule
			# //// is offered only when the cart falls inside one of its Shipping Rule Condition
			# //// bands, read on the axis the rule itself declares (calculate_based_on), with the
			# //// same comparison ShippingRule.get_shipping_amount_from_rules() uses, so what the
			# //// checkout offers is what will actually apply. ▲▲▲
			all_shipping_rules = [x[0] for x in result]
			shipping_rules = [
				rule_name for rule_name in all_shipping_rules
				if _shipping_rule_covers_cart(rule_name, quotation)
			]

	return shipping_rules

def get_address_territory(address_name):
	"""Tries to match city, state and country of address to existing territory"""
	territory = None

	if address_name:
		address_fields = frappe.db.get_value("Address", address_name, ["city", "state", "country"])
		for value in address_fields:
			territory = frappe.db.get_value("Territory", value)
			if territory:
				break

	return territory

def show_terms(doc):
	return doc.tc_name

@frappe.whitelist(allow_guest=True)
# //// Neoffice — added endpoint, and it REPLACES upstream's apply_coupon_code /
# //// remove_coupon_code pair at this position (ours live further down, returning the
# //// updated quotation). The checkout needs the customer type and name to decide
# //// between the private and the company form (48e2708353, 2025-03-13).
def get_customer_info():
	"""Get customer information including customer type and name from the current quotation"""
	try:
		quotation = get_cart_quotation().get('doc')
		if not quotation or not quotation.party_name:
			return None
			
		customer_doc = frappe.get_doc("Customer", quotation.party_name)
		return {
			"customer_type": customer_doc.customer_type,
			"customer_name": customer_doc.customer_name
		}
	except Exception as e:
		frappe.log_error(f"Error in get_customer_info", e)
		return None


# //// Neoffice — added endpoint: the buyer edits their name / individual-vs-company on
# //// the checkout (48e2708353, 2025-03-13). ▼▼▼
# //// It used to end on rename_doc("Customer", …, force=True, ignore_permissions=True)
# //// with a name the CALLER supplies, guarded only by the quotation being the caller's
# //// own cart. A portal user could therefore rename their Customer record to anything:
# //// force=True drops the doctype's allow_rename check and the permission check, and a
# //// Customer rename cascades through every document that links it — quotations, orders,
# //// invoices, payments, GL entries — plus its Contacts, Addresses and Portal Users.
# //// Renaming is a desk operation, never a checkout one.
# //// What the checkout actually needs is the DISPLAYED name, which is `customer_name`:
# //// ERPNext keeps `name` and `customer_name` apart on purpose (editing a customer in
# //// the desk changes customer_name and leaves the record id alone), the portal reads
# //// doc.customer_name everywhere (order.html, checkout.html), and get_customer_info()
# //// below returns customer_name too. So the field is written, the address titles that
# //// display it are refreshed, the cart quotation's own fetched copy is refreshed — and
# //// no record is renamed. ▲▲▲
# //// Neoffice — POST only, and typed: this commits on its own, so a link in a page or a mail renamed the
# //// customer.
@frappe.whitelist(methods=["POST"])
# permission-check: ok writes the party of the session's own cart
def update_customer_info(customer_name: str | None = None, customer_type: str | None = None):
	"""Update customer information and related addresses"""
	try:
		quotation = get_cart_quotation().get('doc')
		if not quotation or not quotation.party_name:
			# //// Neoffice — the checkout shows this message; it has to be translated.
			return {"success": False, "message": _("No quotation or customer found")}

		customer_doc = frappe.get_doc("Customer", quotation.party_name)
		# //// Neoffice — kept to tell whether the displayed name really changed, since the
		# //// record is no longer renamed (see the block marker above).
		previous_customer_name = customer_doc.customer_name

		# Update customer fields if provided
		if customer_name:
			customer_doc.customer_name = customer_name
		if customer_type:
			customer_doc.customer_type = customer_type

		# Make sure default_currency is set
		if not customer_doc.get("default_currency"):
			from webshop.webshop.doctype.webshop_settings.webshop_settings import get_shopping_cart_settings
			cart_settings = get_shopping_cart_settings()
			if cart_settings.company:
				customer_doc.default_currency = frappe.get_cached_value("Company", cart_settings.company, "default_currency")

		customer_doc.save(ignore_permissions=True)

		# //// Neoffice — the displayed name changed: refresh what copies it. The addresses
		# //// carry it in their title, and the cart quotation holds a fetched copy that the
		# //// order page prints — it would otherwise stay stale until the next save. See the
		# //// block marker above: the Customer record itself is NOT renamed.
		if customer_name and customer_name != previous_customer_name:
			for address_name in (quotation.customer_address, quotation.shipping_address_name):
				if address_name:
					address = frappe.get_doc("Address", address_name)
					address.address_title = f"{customer_name} - {address.address_type}"
					address.save(ignore_permissions=True)

			frappe.db.set_value("Quotation", quotation.name, "customer_name", customer_name)

		frappe.db.commit()
		return {
			"success": True,
			# //// Neoffice — translated: the checkout surfaces this string.
			"message": _("Customer information updated successfully")
		}
	except Exception as e:
		frappe.db.rollback()
		# //// Neoffice — the failure is logged with its traceback and the browser gets a
		# //// generic sentence: str(e) hands a raw exception message to the shop's visitors.
		frappe.log_error("Cart: customer update failed", frappe.get_traceback())
		# //// Neoffice — one generic translated sentence for the browser, never str(e).
		return {
			"success": False,
			"message": _("Could not update the customer details")
		}

# //// Neoffice — added endpoint: the checkout writes the contact (name, phone,
# //// company) back onto the customer's Contact, which upstream only lets the desk do
# //// (48e2708353, 2025-03-13; is_primary_mobile_no rather than is_primary_phone,
# //// 74403819fc, 2025-11-27 — a mobile number written to the phone field never showed
# //// on the portal).
@frappe.whitelist()
# permission-check: ok the session's own cart, and a contact of theirs (get_contact_of_their_own)
def update_contact_info(first_name, last_name, email=None, phone=None, company_name=None):
	"""Update contact information from checkout page"""
	if not frappe.session.user:
		# //// Neoffice — translated: every message of this endpoint is shown by the checkout.
		return {
			"success": False,
			"message": _("User not logged in")
		}

	# //// Neoffice — same contract as update_customer_info above: the whole body is
	# //// wrapped so the checkout always gets the success/message shape back.
	try:
		# Get current quotation
		quotation = get_cart_quotation().get('doc')
		if not quotation:
			# //// Neoffice — translated, see the guard at the top of this endpoint.
			return {
				"success": False,
				"message": _("No active quotation found")
			}

		# Check if contact exists for user
		contact_found = False
		if quotation.party_name:
			# Check if a contact exists directly for the user
			contact_name = get_contact_name(get_email_address())  # //// Neoffice (16) — by e-mail
			if contact_name:
				contact = frappe.get_doc("Contact", contact_name)
				contact_found = True
			else:
				# If no contact is directly linked to the user, check for contacts linked to the customer
				contacts = frappe.get_all("Dynamic Link", 
					fields=["parent"], 
					filters={
						"link_doctype": "Customer", 
						"link_name": quotation.party_name,
						"parenttype": "Contact"
					})
				
				if contacts:
					# Use the first contact linked to the customer
					contact = frappe.get_doc("Contact", contacts[0].parent)
					contact_found = True
					
					# Update the link with the current user
					contact.user = frappe.session.user
					
					# Check and update email if necessary
					if email and not any(e.email_id == email for e in contact.email_ids):
						for e in contact.email_ids:
							e.is_primary = 0
						contact.append("email_ids", {"email_id": email, "is_primary": 1})
		
		# If no contact was found, create a new one
		if not contact_found:
			contact = frappe.new_doc("Contact")
			contact.user = frappe.session.user
			contact.append("links", {
				"link_doctype": "Customer",
				"link_name": quotation.party_name
			})

		# //// Neoffice — see get_contact_of_their_own().
		contact = get_contact_of_their_own(contact, quotation.party_name)

		# Update contact information
		contact.first_name = first_name
		contact.last_name = last_name
		contact.full_name = f"{first_name} {last_name}"
		contact.is_primary_contact = 1  # Set as primary contact
		contact.is_billing_contact = 1  # Set as billing contact
		
		# Update company name if provided
		if company_name:
			contact.company_name = company_name
		
		# Update or add email
		if email:
			if not contact.email_ids:
				contact.append("email_ids", {
					"email_id": email,
					"is_primary": 1
				})
			else:
				contact.email_ids[0].email_id = email
		
		# Update or add phone (as mobile number)
		if phone:
			contact.phone = phone  # Set the main phone field
			contact.mobile_no = phone  # Also set mobile_no field
			if not contact.phone_nos:
				contact.append("phone_nos", {
					"phone": phone,
					"is_primary_mobile_no": 1
				})
			else:
				contact.phone_nos[0].phone = phone
				contact.phone_nos[0].is_primary_mobile_no = 1
				contact.phone_nos[0].is_primary_phone = 0

		# //// Neoffice — the contact written from the checkout also carries the billing
		# //// address and is saved with ignore_mandatory, because a shop's Contact often
		# //// has mandatory custom fields the buyer is never shown; the quotation is then
		# //// re-pointed at it, otherwise the order kept a contact that no longer matches
		# //// what the buyer typed (48e2708353, 2025-03-13; 74403819fc, 2025-11-27).
		# Set billing address
		if quotation.customer_address:
			contact.address = quotation.customer_address

		# //// Neoffice — ignore_mandatory: a shop's Contact often carries mandatory custom
		# //// fields the buyer is never shown, and the save then failed silently.
		contact.flags.ignore_mandatory = True
		contact.save(ignore_permissions=True)

		# //// Neoffice — the quotation is re-pointed at the contact just written, otherwise
		# //// the order kept a contact that no longer matches what the buyer typed.
		# Update quotation's contact_person
		quotation.contact_person = contact.name
		# //// Neoffice — save_as_shop, not a plain save (#277): validate prices every line, and upstream v15.123.0 reads the Item there on the SESSION user (41effcf754), which a portal customer or a visitor may not
		save_as_shop(quotation, ignore_permissions=True)

		# //// Neoffice — the checkout reads this shape (success/message) rather than a
		# //// document; see update_customer_info above. The message is translated because the
		# //// checkout prints it.
		return {
			"success": True,
			"message": _("Contact information updated successfully")
		}

	# //// Neoffice — the checkout must not break on a contact it could not save: the
	# //// failure is reported in the same success/message shape and the buyer keeps
	# //// going (48e2708353, 2025-03-13). ▼▼▼
	# //// It used to return str(e) and log nothing: the shop's visitors were shown a raw
	# //// exception message (a mandatory field name, a doctype, a SQL fragment) while the
	# //// only trace of the failure — the traceback — was thrown away, so nobody could tell
	# //// afterwards WHY a checkout had failed. The traceback now goes to Error Log with the
	# //// two-argument form (title ≤ 140 chars, message), and the buyer gets one translated
	# //// sentence. The JSON shape the checkout reads is unchanged. ▲▲▲
	except Exception:
		frappe.log_error("Cart: contact update failed", frappe.get_traceback())
		# //// Neoffice — one generic translated sentence for the browser, never str(e).
		return {
			"success": False,
			"message": _("Could not update the contact details")
		}

# //// Neoffice — typed: a JSON body made `applied_code` a filter, so a card or a coupon was spent, or its
# //// code walked, without knowing it. Limited as check_gift_cards is: the answers tell a code that exists
# //// from one that does not.
@frappe.whitelist(allow_guest=True)
@rate_limit(limit=60, seconds=60)
# permission-check: ok the session's own cart; the exact code is the credential
def apply_coupon_code(applied_code: str, applied_referral_sales_partner: str | None = None):
    quotation = True

    if not applied_code:
        frappe.throw(_("Please enter a coupon code"))

    coupon_list = frappe.get_all("Coupon Code", filters={"coupon_code": applied_code})
    # //// Neoffice — the checkout re-applies a coupon it had to remove for a
    # //// moment (shipping rule, quantity change), and what the quotation holds
    # //// is the document name, not the code a customer types. Fall back to it.
    if not coupon_list and frappe.db.exists("Coupon Code", applied_code):
        coupon_list = [frappe._dict(name=applied_code)]
    if not coupon_list:
        frappe.throw(_("Please enter a valid coupon code"))

    coupon_name = coupon_list[0].name
    
    # Get the coupon document to check usage limits
    coupon_doc = frappe.get_doc("Coupon Code", coupon_name)
    
    # Check coupon validity based on type
    if coupon_doc.coupon_type == "Promotional":
        # For promotional coupons, check maximum usage limit
        if coupon_doc.maximum_use and coupon_doc.used >= coupon_doc.maximum_use:
            frappe.throw(_("This coupon code has reached its maximum usage limit"))
    elif coupon_doc.coupon_type == "Gift Card":
        # For gift cards, we also need to check maximum usage limit
        # Gift cards should only be used up to their maximum_use value
        if coupon_doc.maximum_use and coupon_doc.used >= coupon_doc.maximum_use:
            frappe.throw(_("This gift card has already been used and cannot be applied again"))
    
    # Check date validity
    # //// Neoffice — the day of the site: the server's clock is UTC, a coupon of the day was refused until one in the morning
    from frappe.utils import getdate
    today = getdate()
    
    if coupon_doc.valid_from and getdate(coupon_doc.valid_from) > today:
        frappe.throw(_("This coupon code is not yet valid"))
        
    if coupon_doc.valid_upto and getdate(coupon_doc.valid_upto) < today:
        frappe.throw(_("This coupon code has expired"))

    # Import validate_coupon_code but we've already done our custom validations
    from erpnext.accounts.doctype.pricing_rule.utils import validate_coupon_code
    validate_coupon_code(coupon_name)
    quotation = _get_cart_quotation()
    quotation.ignore_pricing_rule = 0  # upstream 16
    
    # //// Neoffice — both families, and the balance is what decides (2026-09-22).
    # //// This read `coupon_type == "Gift Card"` alone, so a card issued by the till
    # //// fell through to the promotional branch below: its discount came from its
    # //// Pricing Rule and its balance was never touched. See is_gift_card_coupon().
    if is_gift_card_coupon(coupon_doc) and flt(coupon_doc.get("gift_card_amount")) <= 0:
        frappe.throw(_("This gift card has no remaining balance"))
    is_gift_card = is_gift_card_coupon(coupon_doc) and hasattr(coupon_doc, "gift_card_amount")
    
    # Store coupon information in custom fields but NOT in the coupon_code field
    # This avoids standard processing of the coupon
    quotation.temp_coupon_code = coupon_name
    
    # For gift cards, we need to store the original amount for later processing
    if is_gift_card:
        gift_card_amount = flt(coupon_doc.gift_card_amount)
        
        # Set the gift card coupon reference and amount
        quotation.gift_card_coupon = coupon_name
        quotation.gift_card_original_amount = gift_card_amount
        
        # Calculate the order total before any discount
        order_total = flt(quotation.grand_total) if quotation.grand_total else flt(quotation.rounded_total)
        
        # If gift card amount exceeds total, limit the discount
        if gift_card_amount > order_total and order_total > 0:
            # Calculate the limited discount amount (just enough to make total = 0)
            max_discount = order_total
            
            # Flag for gift card split during order placement
            quotation.gift_card_to_split = 1
        else:
            # Use the full amount
            max_discount = gift_card_amount
            quotation.gift_card_to_split = 0
            
        # Set the discount amount (will be automatically applied)
        quotation.apply_discount_on = "Grand Total"
        quotation.discount_amount = max_discount
        if hasattr(quotation, "base_discount_amount"):
            quotation.base_discount_amount = max_discount
        
        # Add a comment to inform the user if there's excess
        if gift_card_amount > order_total and order_total > 0:
            frappe.get_doc({
                "doctype": "Comment",
                "comment_type": "Info",
                "reference_doctype": "Quotation",
                "reference_name": quotation.name,
                # //// Neoffice — the rest stays on the card: see spend_gift_card
                "content": _(
                    "Gift card amount ({0}) exceeds order total ({1}). The rest ({2}) stays on it."
                ).format(
                    frappe.format(gift_card_amount, dict(fieldtype="Currency")),
                    frappe.format(order_total, dict(fieldtype="Currency")),
                    frappe.format(gift_card_amount - order_total, dict(fieldtype="Currency"))
                )
            }).insert(ignore_permissions=True)
    else:
        # For regular coupons, we need to calculate and apply the discount ourselves
        # so that we can control exactly how it's applied
        quotation.coupon_code = coupon_name
        
    # Save without setting coupon_code
    quotation.flags.ignore_permissions = True
    # //// Neoffice — save_as_shop, not a plain save (#277): validate prices every line, and upstream v15.123.0 reads the Item there on the SESSION user (41effcf754), which a portal customer or a visitor may not
    save_as_shop(quotation)
    
    # For regular coupons (not gift cards), check that discount does not exceed total amount
    if quotation.discount_amount > quotation.rounded_total and not is_gift_card:
        # Remove if discount is too high and it's not a gift card
        quotation.temp_coupon_code = ""
        quotation.discount_amount = 0
        quotation.flags.ignore_permissions = True
        save_as_shop(quotation)  # //// Neoffice — see above (#277, 41effcf754)
        frappe.throw(_("Discount value cannot exceed total amount"))

    if applied_referral_sales_partner:
        sales_partner_list = frappe.get_all(
            "Sales Partner", filters={"referral_code": applied_referral_sales_partner}
        )
        if sales_partner_list:
            sales_partner_name = sales_partner_list[0].name
            quotation.referral_sales_partner = sales_partner_name
            quotation.flags.ignore_permissions = True
            save_as_shop(quotation)  # //// Neoffice — see above (#277, 41effcf754)

    return quotation

# //// Neoffice — upstream: @frappe.whitelist(). Opened to guests with the guest cart;
# //// the quotation is resolved from the session, never from an argument. The body
# //// below also clears the gift-card state (see the marker inside).
@frappe.whitelist(allow_guest=True)
def remove_coupon_code():
	quotation = _get_cart_quotation()
	# //// Neoffice — upstream's remove_coupon_code clears coupon_code and
	# //// referral_sales_partner. Ours must also drop the gift-card state (the coupon, its
	# //// original amount and the discount it applied), otherwise removing a gift card
	# //// left the discount on the cart and the buyer paid nothing (618eedfdb8,
	# //// 2025-03-24; 1fe57465ee, 2026-09-03).
	# Clear our temporary coupon code
	quotation.temp_coupon_code = ""
	# Clear coupon code
	quotation.coupon_code = ""
	# upstream 16: the referral partner and the percentage leave with the coupon.
	# //// Neoffice (16) — upstream also sets ignore_pricing_rule = 1 here; not taken: it would switch off
	# //// every other Pricing Rule of the cart (volume prices, cross-sell offers) until a coupon is applied.
	quotation.referral_sales_partner = ""
	quotation.additional_discount_percentage = 0
	# Clear any gift card information
	if hasattr(quotation, "gift_card_coupon"):
		quotation.gift_card_coupon = ""
	if hasattr(quotation, "gift_card_original_amount"):
		quotation.gift_card_original_amount = 0
	# Clear discount
	quotation.discount_amount = 0
	if hasattr(quotation, "base_discount_amount"):
		quotation.base_discount_amount = 0
	quotation.flags.ignore_permissions = True
	# //// Neoffice — save_as_shop, not a plain save (#277): validate prices every line, and upstream v15.123.0 reads the Item there on the SESSION user (41effcf754), which a portal customer or a visitor may not
	save_as_shop(quotation)
	# //// Neoffice — upstream returns None. The checkout renders the summary from the
	# //// returned document, so returning nothing left the coupon row on screen after it
	# //// was removed (b370403e2d, 2026-05-20 "loyalty and coupon endpoints return the
	# //// updated quotation").
	# Return the updated quotation doc so the checkout JS can refresh the
	# order summary (drop the coupon row).
	return quotation

# //// Neoffice — added endpoint: re-renders the coupon block after a change, so the
# //// cart does not reload. allow_guest because the cart page is public; it reads only
# //// the caller's own quotation.
@frappe.whitelist(allow_guest=True)
def get_coupon_html():
	quotation = _get_cart_quotation()
	cart_settings = frappe.get_cached_doc("Webshop Settings")
	context = {
		"doc": quotation,
		"cart_settings": cart_settings,
		"show_coupon_code": 1
	}
	return frappe.render_template("templates/includes/coupon_form.html", context)

# //// Neoffice — added endpoint: the loyalty block, with the balance rounded DOWN to a
# //// multiple of ten because a programme redeems in tens and the buyer was offered a
# //// number they could not spend (3bc2d836f1, 2025-02-11).
# //// Re-indented with tabs: it came in with four-space indentation while cart.py —
# //// upstream included — is tab-indented. Whitespace only, no behaviour change.
@frappe.whitelist(allow_guest=True)
def get_loyalty_points_html():
	quotation = _get_cart_quotation()
	cart_settings = frappe.get_cached_doc("Webshop Settings")
	
	# Check if user is logged in and get loyalty points
	customer_info = get_party()
	customer = customer_info.name if customer_info else None
	
	# Get available loyalty points
	loyalty_points_details = {}
	if customer:
		try:
			# Get customer's loyalty program first
			loyalty_program = frappe.db.get_value("Customer", customer, "loyalty_program")
			if loyalty_program:
				# //// Neoffice — through loyalty_rights (see the import): a visitor stands for the
				# //// shop's shared guest customer, whose balance is nobody's, and gets 0 points
				loyalty_points_details = customer_loyalty_details(
					customer,
					loyalty_program,
					company=quotation.company,
					silent=True
				) or frappe._dict({"loyalty_points": 0})  # //// Neoffice — see above
		except Exception as e:
			frappe.log_error(f"Error getting loyalty points", e)
			loyalty_points_details = frappe._dict({"loyalty_points": 0})
	else:
		loyalty_points_details = frappe._dict({"loyalty_points": 0})

	# //// Neoffice — see the block marker above; re-indented with tabs, nothing else.
	# Round loyalty points to nearest 10
	import math
	raw_loyalty_points = float(loyalty_points_details.get("loyalty_points", 0))
	rounded_loyalty_points = math.floor(raw_loyalty_points / 10) * 10
	
	# Update the loyalty_points_details with rounded points
	loyalty_points_details["loyalty_points"] = rounded_loyalty_points
	
	# Calculate equivalent value based on rounded points
	conversion_factor = loyalty_points_details.get("conversion_factor", 0)
	equivalent_value = rounded_loyalty_points * conversion_factor
	
	context = {
		"doc": quotation,
		"cart_settings": cart_settings,
		"available_loyalty_points": rounded_loyalty_points,
		"conversion_factor": conversion_factor,
		"loyalty_points_value": format_currency_value(equivalent_value, currency=quotation.currency),
	}
	
	return frappe.render_template("templates/includes/loyalty_points_form.html", context)

# //// Neoffice — added endpoint (replaces upstream's remove_coupon_code at this
# //// position). Spends points on the cart: checks the balance, caps the value at the
# //// cart total, books the negative charge line and writes the Loyalty Point Entry so
# //// the balance is really held while the order is being paid (3bc2d836f1,
# //// 2025-02-11). It returns the updated quotation for the same reason as
# //// remove_coupon_code above (b370403e2d, 2026-05-20).
@frappe.whitelist(allow_guest=True)
def apply_loyalty_points(points):
	quotation = _get_cart_quotation()
	points = float(points)
	# //// Neoffice — only a positive number of points is spent: a negative one passed both checks below
	# //// and wrote a POSITIVE Loyalty Point Entry, which raised the balance it was meant to hold
	if points <= 0:
		frappe.throw(_("Enter Loyalty Points"))
	
	# Get customer
	customer_info = get_party()
	customer = customer_info.name if customer_info else None
	if not customer:
		frappe.throw(_("Please log in to use your loyalty points"))
	
	# //// Neoffice — a visitor stands for the shop's shared guest customer: its points are
	# //// nobody's to spend (loyalty_rights). Upstream refuses them too, with a PermissionError.
	if not may_see_loyalty_of(customer):
		frappe.throw(_("Please log in to use your loyalty points"))

	# Get customer's loyalty program
	loyalty_program = frappe.db.get_value("Customer", customer, "loyalty_program")
	if not loyalty_program:
		frappe.throw(_("You do not have an active loyalty program"))

	# //// Neoffice — points applied again: the hold written the first time is dropped first, as
	# //// remove_loyalty_points does. It stayed behind, orphaned (the cart keeps only the latest), and
	# //// held those points for good; dropped before the balance is read, which it lowered.
	if quotation.get("loyalty_point_entry"):
		frappe.db.delete(
			"Loyalty Point Entry",
			{"name": quotation.loyalty_point_entry, "invoice_type": "Quotation", "invoice": quotation.name},
		)
	
	# Check if customer has enough points
	# //// Neoffice — through loyalty_rights (see the import), checked just above
	loyalty_points_details = customer_loyalty_details(
		customer,
		loyalty_program,
		company=quotation.company,
		silent=True
	)
	
	available_points = loyalty_points_details.get("loyalty_points", 0)
	if points > available_points:
		frappe.throw(_("You do not have enough loyalty points ({0} points available)").format(available_points))
	
	# Calculate discount amount
	float_precision = cint(frappe.db.get_default("float_precision")) or 2
	conversion_factor = loyalty_points_details.get("conversion_factor", 0)
	loyalty_amount = flt(points * conversion_factor, float_precision)

	# Limit loyalty_amount to 2 decimal places
	if loyalty_amount > quotation.rounded_total:
		frappe.throw(_("Loyalty points value cannot exceed total amount"))
	
	# Get loyalty program details
	loyalty_program_doc = frappe.get_doc("Loyalty Program", loyalty_program)
	
	# Apply points and discount
	quotation.loyalty_points = points
	quotation.loyalty_amount = loyalty_amount
	quotation.loyalty_program = loyalty_program
	
	# Add or update loyalty points tax line
	existing_loyalty_charge = None
	for tax in quotation.taxes:
		if tax.is_loyalty_points_reduction:
			existing_loyalty_charge = tax
			break
	
	if existing_loyalty_charge:
		existing_loyalty_charge.tax_amount = -loyalty_amount
	else:
		apply_loyalty_points_tax(quotation)
	
	# Create loyalty point entry
	loyalty_point_entry = frappe.get_doc({
		"doctype": "Loyalty Point Entry",
		"loyalty_program": loyalty_program,
		"loyalty_program_tier": frappe.db.get_value("Customer", customer, "loyalty_program_tier"),
		"customer": customer,
		"invoice_type": "Quotation",
		"invoice": quotation.name,
		"loyalty_points": -points,  # Negative because it's a points usage
		"purchase_amount": quotation.grand_total,
		"expiry_date": frappe.utils.today(),
		"posting_date": frappe.utils.today(),
		"company": quotation.company
	})
	loyalty_point_entry.insert(ignore_permissions=True)
	
	# Save loyalty point entry ID in quotation for later deletion
	quotation.loyalty_point_entry = loyalty_point_entry.name
	
	# Recalculate taxes and totals
	quotation.calculate_taxes_and_totals()

	quotation.flags.ignore_permissions = True
	# //// Neoffice — save_as_shop, not a plain save (#277): validate prices every line, and upstream v15.123.0 reads the Item there on the SESSION user (41effcf754), which a portal customer or a visitor may not
	save_as_shop(quotation)

	# //// Neoffice — see apply_loyalty_points above (b370403e2d, 2026-05-20).
	# Return the updated quotation doc — the checkout JS feeds it to
	# updateOrderSummaryFromDoc() to render the loyalty discount row.
	return quotation

# //// Neoffice — added endpoint: gives the points back, drops the charge line and
# //// forces a full recalculation — symmetric with apply_loyalty_points, which is the
# //// part that was missing when the totals kept the discount after the points were
# //// removed (b370403e2d, 2026-05-20).
# //// Neoffice — POST only: this deletes the entry that holds the points, and commits on its own, so a link
# //// in a page or a mail gave the points back while the cart kept its discount.
@frappe.whitelist(allow_guest=True, methods=["POST"])
def remove_loyalty_points():  # permission-check: ok the session's own cart, no argument
	quotation = _get_cart_quotation()
	
	# //// Neoffice — the Loyalty Point Entry written when the points were spent has to be
	# //// deleted, not just zeroed: it holds the customer's balance down (3bc2d836f1,
	# //// 2025-02-11).
	# Delete loyalty point entry if it exists
	if quotation.loyalty_point_entry:
		frappe.db.sql("""DELETE FROM `tabLoyalty Point Entry` WHERE name = %s""", quotation.loyalty_point_entry)
		frappe.db.commit()
		quotation.loyalty_point_entry = None
	
	# Reset loyalty points and discount
	quotation.loyalty_points = 0
	quotation.loyalty_amount = 0
	quotation.loyalty_program = None
	
	# Remove loyalty points tax line
	taxes_to_keep = []
	for tax in quotation.taxes:
		if not tax.is_loyalty_points_reduction:
			taxes_to_keep.append(tax)
	quotation.taxes = taxes_to_keep

	# Force a full recalculation so rounded_total / grand_total drop the
	# loyalty discount — symmetric with apply_loyalty_points above.
	quotation.calculate_taxes_and_totals()

	# //// Neoffice — saved with ignore_permissions because a guest checkout writes its own
	# //// cart, and the updated document is returned so the checkout can redraw the
	# //// summary without a reload (b370403e2d, 2026-05-20).
	quotation.flags.ignore_permissions = True
	# //// Neoffice — save_as_shop, not a plain save (#277): validate prices every line, and upstream v15.123.0 reads the Item there on the SESSION user (41effcf754), which a portal customer or a visitor may not
	save_as_shop(quotation)

	# //// Neoffice — upstream returns None here too (b370403e2d, 2026-05-20).
	# Return the updated quotation doc so the checkout JS can refresh the
	# order summary (drop the loyalty row).
	return quotation

@frappe.whitelist(allow_guest=True)
def is_gift_card_item(item_code):
	"""Check if an item is a gift card"""
	try:
		website_item = frappe.get_cached_doc("Website Item", {"item_code": item_code})
		return website_item.is_gift_card if website_item else False
	except frappe.DoesNotExistError:
		# If Website Item doesn't exist, it's not a gift card
		return False


# //// Neoffice — added endpoint. The checkout asked "is this a gift card?" one
# //// item at a time, awaiting each round trip before starting the next: a cart
# //// of six items meant six chained requests just to decide which step comes
# //// after the address. One query answers for the whole cart.
@frappe.whitelist(allow_guest=True)
def are_gift_card_items(item_codes):
	"""Map of item_code -> is_gift_card for several items at once."""
	if isinstance(item_codes, str):
		item_codes = frappe.parse_json(item_codes)
	if not item_codes:
		return {}

	# Unique codes, and never trust the browser on the size of the list.
	item_codes = list({c for c in item_codes if c})[:200]
	rows = frappe.get_all(
		"Website Item",
		filters={"item_code": ["in", item_codes]},
		fields=["item_code", "is_gift_card"],
	)
	found = {r.item_code: bool(r.is_gift_card) for r in rows}
	# An item with no Website Item is not a gift card, as above.
	return {code: found.get(code, False) for code in item_codes}

def remove_quotation_loyalty_points(doc, method=None):
	"""Remove loyalty points related to a specific quotation"""
	
	if isinstance(doc, str):
		quotation_name = doc
	else:
		quotation_name = doc.name

	# Check if quotation exists
	if not frappe.db.exists("Quotation", quotation_name):
		return False

	# Find loyalty point entries related to this quotation
	loyalty_entries = frappe.get_all(
		"Loyalty Point Entry",
		filters={
			"invoice_type": "Quotation",
			"invoice": quotation_name
		},
		fields=["name"]
	)

	if loyalty_entries:
		# First, update entries to remove link to quotation
		for entry in loyalty_entries:
			frappe.db.sql(
				"""DELETE FROM `tabLoyalty Point Entry` WHERE name = %s""",
				entry.name
			)
		# //// Neoffice — no commit here (maintenance#3943): this runs while the cart is deleted or cancelled, and a commit
		# //// gave the points back even when that was then refused.
		return True
	
	return False

# Check if gift cards exist
# //// Neoffice — rate limited (#953). Open to guests and answering « this code exists », it was an
# //// oracle with no limit. The item page calls it once per gift card bought, to avoid a duplicate
# //// code: 60 a minute per address is far above that and far below a search.
@frappe.whitelist(allow_guest=True)
@rate_limit(limit=60, seconds=60)
# //// Neoffice — typed: a JSON body made `code` a filter on every code (#2296).
def check_gift_cards(code: str):  # permission-check: ok says whether one exact code exists, limited
	"""Check if gift cards exist"""
	
	coupon_code = frappe.db.exists("Coupon Code", {"coupon_code": code})
	return bool(coupon_code)

def create_gift_cards_from_invoice(doc, method=None):
	"""Create gift cards for gift card items in a paid invoice"""
	# //// Neoffice — this hook runs at the submit of every invoice, a paid or an unpaid one: see the function
	# //// (#2296)
	spend_gift_card_of_invoice(doc)
	try:
		sales_invoice = doc
		if not sales_invoice.docstatus == 1 or sales_invoice.outstanding_amount > 0 or sales_invoice.is_pos == 1:
			return
		# //// Neoffice — an invoice amended from a cancelled sale keeps the codes of its cards on its line, so no new card is
		# //// made below: paid, it takes back the cards the cancel had voided (gift_card_sale, maintenance#2816)
		from webshop.webshop.shopping_cart.gift_card_sale import give_the_cards_to_the_amendment

		give_the_cards_to_the_amendment(sales_invoice)

		# Check if any gift card item
		for item in sales_invoice.items:
			if not is_gift_card_item(item.item_code):
				continue
				
			gift_card_data = json.loads(item.gift_card_data) if item.gift_card_data else None
			# //// Neoffice — the cards of the line already made: by the codes the server minted (#953), see _cards_of_the_line_exist
			if _cards_of_the_line_exist(gift_card_data):
				return

		# Check validity settings in Webshop Settings
		settings = frappe.get_single("Webshop Settings")
		validity_months = cint(settings.get("number_of_valid_months", 0))
		valid_from = frappe.utils.today()
		valid_upto = frappe.utils.add_months(valid_from, validity_months) if validity_months > 0 else None

		for item in sales_invoice.items:
			if not is_gift_card_item(item.item_code):
				continue

			# Find or create a Pricing Rule
			pricing_rule_filters = {
				"apply_on": "Transaction",
				"price_or_product_discount": "Price",
				"is_cumulative": 1,
				"valid_upto": "2999-12-31",
				"selling": 1,
				"buying": 0,
				"coupon_code_based": 1,
				"disable": 0,
				"margin_type": "Amount",
				"rate_or_discount": "Discount Amount",
				"discount_amount": item.rate
			}
						
			pricing_rule = frappe.db.exists("Pricing Rule", pricing_rule_filters)
			pricing_rule_name = pricing_rule if pricing_rule else None
			
			if not pricing_rule:
				try:
					pricing_rule = frappe.get_doc({
						"doctype": "Pricing Rule",
						"title": f"{_('Gift Card')} {item.rate:.2f}",
						**pricing_rule_filters
					})

					pricing_rule.ignore_permissions = True
					pricing_rule.insert(ignore_permissions=True)
					pricing_rule_name = pricing_rule.name
					
				except Exception as e:
					frappe.log_error("Gift Card - Error Pricing Rule",f"Error creating Pricing Rule: {str(e)}\nData: {pricing_rule.as_dict()}")
					raise

			# Create a gift card for each quantity
			# //// Neoffice — the codes minted for this line, written back on it below (#953)
			minted = []
			for i in range(cint(item.qty)):
				try:
					# //// Neoffice — every card gets a code of the server's own (#953): the line's code was the one the buyer's browser
					# //// had chosen (suffixed -1, -2 for a quantity), and a line without one got ten characters.
					coupon_code = _new_gift_card_code()
					minted.append(coupon_code)

					# Build unique coupon_name with index when qty > 1
					if cint(item.qty) > 1:
						coupon_name = _("Gift card {0} - {1} - {2} ({3}/{4})").format(
							format_currency_value(item.rate, currency=sales_invoice.currency),
							sales_invoice.customer,
							coupon_code,
							i + 1,
							cint(item.qty)
						)
					else:
						coupon_name = _("Gift card {0} - {1} - {2}").format(
							format_currency_value(item.rate, currency=sales_invoice.currency),
							sales_invoice.customer,
							coupon_code
						)

					customer = frappe.get_doc("Customer", sales_invoice.customer)

					gift_card = frappe.get_doc({
						"doctype": "Coupon Code",
						"coupon_name": coupon_name,
						"coupon_type": "Gift Card",
						"coupon_code": coupon_code,
						"pricing_rule": pricing_rule_name,
						"valid_from": valid_from,
						"valid_upto": valid_upto,
						"maximum_use": 9999,
						"used": 0,
						"customer": sales_invoice.customer,
						"sales_invoice": sales_invoice.name,
						"gift_card_amount": item.rate,
						"owner":  customer.portal_users[0].user,
						# //// Neoffice — how the card was sold and the account its sale credited, which decide how it is spent (maintenance#2639)
						**card_payment.origin_of_a_new_card(sales_invoice, item),
					})

					gift_card.ignore_permissions = True
					gift_card.insert(ignore_permissions=True)
					gift_card.save(ignore_permissions=True)
					
					# Update owner
					user_email = None
					if customer.portal_users:
						user = customer.portal_users[0].user
						user_email = user
						frappe.db.sql("""
							UPDATE `tabCoupon Code`
							SET `owner` = %s, `modified_by` = %s
							WHERE name = %s
						""", (user, user, gift_card.name))
					# //// Neoffice — no commit here (maintenance#3943): this runs inside the submit of the invoice or of its payment, and
					# //// a commit kept half of it, and the card, when anything after it failed.
					
					# Send notification if configured
					# //// Neoffice — the e-mail leaves once the sale is committed (maintenance#3943): this fork's sendmail sends
					# //// at once and commits, so the buyer received the code of a card whose sale could still be refused.
					webshop_settings = frappe.get_doc("Webshop Settings")
					if webshop_settings.gift_card_notification and user_email:
						_queue_the_gift_card(gift_card.name, webshop_settings.gift_card_notification, user_email)
					
				except Exception as e:
					frappe.log_error("Gift Card - Error creation",f"Error creating Gift Card: {str(e)}\nData: {gift_card.as_dict() if 'gift_card' in locals() else 'Not created'}")
					raise

			# //// Neoffice — the line keeps the codes of its cards (#953): the next run of the hook (a payment of the invoice) finds them
			# //// and makes no second card; the browser's code, if a line from before carried one, goes.
			if minted:
				line_data = json.loads(item.gift_card_data) if item.gift_card_data else {}
				line_data = line_data if isinstance(line_data, dict) else {}
				line_data.pop("code", None)
				line_data["codes"] = minted
				frappe.db.set_value(
					"Sales Invoice Item", item.name, "gift_card_data", json.dumps(line_data), update_modified=False
				)

	except Exception as e:
		frappe.log_error("Gift Card - General error",f"General error creating Gift Card: {str(e)}")
		raise

# //// Neoffice — added (maintenance#3943), see create_gift_cards_from_invoice
def _queue_the_gift_card(card_name, notification, recipient):
	"""Queue the e-mail that gives the buyer their new gift card, for after the commit of its sale."""
	try:
		frappe.enqueue(
			"webshop.webshop.shopping_cart.cart.send_new_gift_card",
			queue="short",
			enqueue_after_commit=True,
			card_name=card_name,
			notification=notification,
			recipient=recipient,
			lang=frappe.local.lang,
		)
	except Exception:
		frappe.log_error("Gift Card - Notification not queued", frappe.get_traceback())


# //// Neoffice — added (maintenance#3943): the e-mail as create_gift_cards_from_invoice sent it, in the language of the sale
def send_new_gift_card(card_name, notification, recipient, lang=None):
	"""Background job: the e-mail that gives the buyer their new gift card."""
	from frappe.core.doctype.communication.email import _make

	if lang:
		frappe.local.lang = lang
	try:
		gift_card = frappe.get_doc("Coupon Code", card_name)
		notification = frappe.get_doc("Notification", notification)
		_make(
			doctype=gift_card.doctype,
			name=gift_card.name,
			subject=notification.subject,
			content=frappe.render_template(notification.message, {"doc": gift_card}),
			recipients=[recipient],
			send_email=True,
			communication_medium="Email",
			sender=notification.sender_email,
			sender_full_name=notification.sender,
		)
	except Exception:
		frappe.log_error("Gift Card - Notification Error", frappe.get_traceback())


def check_gift_cards_from_payment(doc, method=None):
	"""Checks payment-related invoices and creates gift cards if necessary"""
	try:
		payment_entry = doc
		
		# Check only validated payments	
		if not payment_entry.docstatus == 1:
			return
			
		# Loop through payment references
		for ref in payment_entry.references:
			if ref.reference_doctype == "Sales Invoice" and ref.outstanding_amount == 0:
				sales_invoice = frappe.get_doc("Sales Invoice", ref.reference_name)
				
				# Check invoice is validated and has no outstanding amount
				if sales_invoice.docstatus == 1 and sales_invoice.outstanding_amount == 0:
					# Create gift cards from invoice
					create_gift_cards_from_invoice(sales_invoice)
					
	except Exception as e:
		frappe.log_error("Gift Card - Payment Check Error", f"Error checking payment for gift cards: {str(e)}")
		raise


# //// Neoffice — added helper (a9615e2771, 2026-08-03 "retirer un morceau d'un sejour
# //// emporte le reste, au bon moment"). ▼▼▼
# //// neoffice_theme's booking module sells a service as one block: the stay, its
# //// tourist tax, its options. Removing one piece has to take the rest with it — and
# //// that has to be decided HERE, in the same gesture, because it is right after this
# //// that webshop chooses whether to delete its draft quotation. Done later, the tax
# //// is left alone in the cart and the empty quotation survives.
# //// The import is optional: a shop without the booking module sees no difference.
# //// (The rationale used to live in the function's docstring, in French; RULE #00 —
# //// it is fork-divergence prose, so it belongs in the marker.) ▲▲▲
def _drop_booking_companions(quotation, removed_item, remaining):
	"""Return the cart lines that do not survive the removal of a stay."""
	try:
		from neoffice_theme.booking.extras import companions_of_a_removed_line
	except ImportError:
		return remaining
	try:
		return companions_of_a_removed_line(quotation, removed_item, remaining)
	except Exception:
		frappe.log_error("Booking: could not clean the cart after removing an item",
			frappe.get_traceback())
		return remaining
