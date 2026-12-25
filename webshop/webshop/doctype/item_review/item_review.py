# Copyright (c) 2021, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

from datetime import datetime

import frappe
from frappe import _
from frappe.contacts.doctype.contact.contact import get_contact_name
from frappe.model.document import Document
from frappe.query_builder import DocType, functions
from frappe.utils import cint, flt, get_email_address

from webshop.webshop.doctype.webshop_settings.webshop_settings import (
	get_shopping_cart_settings,
)

# //// Neoffice — the columns the pages print. A review went out whole: the reviewer's login address next to
# //// the name and the purchase badge the page shows, to any signed-in account. And a page of them had no end
# //// (`end=0`).
REVIEW_FIELDS = (
	"review_title",
	"comment",
	"rating",
	"customer",
	"published_on",
	"verified_purchase",
	"creation",
)
MAX_REVIEWS_PER_PAGE = 50


class UnverifiedReviewer(frappe.ValidationError):
	pass


class ItemReview(Document):
	def after_insert(self):
		# regenerate cache on review creation
		reviews_dict = get_queried_reviews(self.website_item)
		set_reviews_in_cache(self.website_item, reviews_dict)

	def after_delete(self):
		# regenerate cache on review deletion
		reviews_dict = get_queried_reviews(self.website_item)
		set_reviews_in_cache(self.website_item, reviews_dict)


# //// Neoffice — web_item is a name: annotated, a list or a dict from a JSON body is refused. See
# //// REVIEW_FIELDS for the rest.
# permission-check: ok what the product page prints to anyone: the columns of REVIEW_FIELDS, of one item
@frappe.whitelist()
def get_item_reviews(web_item: str, start=0, end=10, data=None):
	"Get Website Item Review Data."
	# //// Neoffice — a page has an end: see MAX_REVIEWS_PER_PAGE.
	start, end = max(cint(start), 0), min(cint(end) if cint(end) > 0 else 10, MAX_REVIEWS_PER_PAGE)
	settings = get_shopping_cart_settings()

	# Get cached reviews for first page (start=0)
	# avoid cache when page is different
	from_cache = not bool(start)

	if not data:
		data = frappe._dict()

	if settings and settings.get("enable_reviews"):
		reviews_cache = frappe.cache().hget("item_reviews", web_item)
		if from_cache and reviews_cache:
			data = reviews_cache
		else:
			data = get_queried_reviews(web_item, start, end, data)
			if from_cache:
				set_reviews_in_cache(web_item, data)

		# //// Neoffice — here and not only in the query: the cache has no end of life and still holds whole rows.
		data["reviews"] = [
			frappe._dict({field: row.get(field) for field in REVIEW_FIELDS}) for row in data["reviews"]
		]

	return data


def get_queried_reviews(web_item, start=0, end=10, data=None):
	"""
	Query Website Item wise reviews and cache if needed.
	Cache stores only first page of reviews i.e. 10 reviews maximum.
	Returns:
	        dict: Containing reviews, average ratings, % of reviews per rating and total reviews.
	"""
	if not data:
		data = frappe._dict()

	data.reviews = frappe.db.get_all(
		"Item Review",
		filters={"website_item": web_item},
		# //// Neoffice — see REVIEW_FIELDS.
		fields=list(REVIEW_FIELDS),
		limit_start=start,
		limit_page_length=end,
	)

	review = DocType("Item Review")

	try:
		rating_data = frappe.db.get_all(
			"Item Review",
			filters={"website_item": web_item},
			fields=[
				functions.Avg(review.rating * 5).as_("average"),
				{"COUNT": "*", "as": "total"},
			],
		)[0]
	except TypeError, AttributeError:
		rating_data = frappe.db.get_all(
			"Item Review",
			filters={"website_item": web_item},
			fields=["avg(rating*5) as average, count(*) as total"],
		)[0]

	data.average_rating = flt(rating_data.average, 5)
	data.average_whole_rating = flt(data.average_rating, 0)

	# get % of reviews per rating
	reviews_per_rating = []
	for i in range(1, 6):
		try:
			count = frappe.db.get_all(
				"Item Review",
				filters={"website_item": web_item, "rating": i / 5},
				fields=[{"COUNT": "*", "as": "count"}],
			)[0].count
		except TypeError, AttributeError:
			count = frappe.db.get_all(
				"Item Review",
				filters={"website_item": web_item, "rating": i / 5},
				fields=["count(*) as count"],
			)[0].count

		percent = flt((count / rating_data.total or 1) * 100, 0) if count else 0
		reviews_per_rating.append(percent)

	data.reviews_per_rating = reviews_per_rating
	data.total_reviews = rating_data.total

	return data


def set_reviews_in_cache(web_item, reviews_dict):
	frappe.cache().hset("item_reviews", web_item, reviews_dict)


# //// Neoffice — the arguments typed: web_item goes into a filter, and a list or a dict from a JSON body is
# //// refused.
# permission-check: ok one review of the session's own customer: the server names user, customer, badge
@frappe.whitelist()
def add_item_review(web_item: str, title: str, rating: float, comment: str | None = None):
	"""Add an Item Review by a user if non-existent."""
	if frappe.session.user == "Guest":
		# guest user should not reach here ideally in the case they do via an API, throw error
		frappe.throw(_("You are not verified to write a review yet."), exc=UnverifiedReviewer)

	if not frappe.db.exists("Item Review", {"user": frappe.session.user, "website_item": web_item}):
		doc = frappe.new_doc("Item Review")
		doc.update(
			{
				"user": frappe.session.user,
				"customer": get_customer(),
				"website_item": web_item,
				"item": frappe.db.get_value("Website Item", web_item, "item_code"),
				"review_title": title,
				"rating": rating,
				"comment": comment,
			}
		)
		doc.published_on = datetime.today().strftime("%d %B %Y")
		# //// Neoffice — the "verified purchase" badge the template already
		# //// renders had no field behind it: has this customer bought the item?
		doc.verified_purchase = 1 if has_bought(doc.customer, doc.item) else 0
		# //// Neoffice — the shop writes the review: the Customer role lost its row on the doctype
		# //// (item_review.json), from which any customer posted in another's name with the badge, or deleted
		# //// another's review, past every check above.
		doc.insert(ignore_permissions=True)


# //// Neoffice — added helper: whether the customer really bought the item, used to flag
# //// a review as a verified purchase — the badge the review card shows and the
# //// purchase follow-up e-mails rely on (5d19e3fed9, 2026-09-03).
def has_bought(customer, item_code):
	if not customer or not item_code:
		return False
	for doctype in ("Sales Order", "Sales Invoice"):
		if frappe.db.sql(
			f"""select 1 from `tab{doctype} Item` i join `tab{doctype}` p on p.name = i.parent
			where p.docstatus = 1 and p.customer = %s and i.item_code = %s limit 1""",
			(customer, item_code),
		):
			return True
	return False


def get_customer(silent=False):
	"""
	silent: Return customer if exists else return nothing. Dont throw error.
	"""
	contact_name = get_contact_name(get_email_address())
	customer = None

	if contact_name:
		contact = frappe.get_doc("Contact", contact_name)
		for link in contact.links:
			if link.link_doctype == "Customer":
				customer = link.link_name
				break

	# //// Neoffice — a buyer taken off that customer's portal users wrote reviews in its name, with its « verified
	# //// purchase »: the contact still names it. See is_taken_off() of cart.py.
	from webshop.webshop.shopping_cart.cart import get_own_customer

	customer = get_own_customer(customer, frappe.session.user)

	if customer:
		return frappe.db.get_value("Customer", customer)
	elif silent:
		return None
	else:
		# should not reach here unless via an API
		frappe.throw(
			_("You are not a verified customer yet. Please contact us to proceed."), exc=UnverifiedReviewer
		)
