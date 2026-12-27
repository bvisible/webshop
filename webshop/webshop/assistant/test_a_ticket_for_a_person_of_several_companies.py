# //// Neoffice — added file (shop assistant, no upstream equivalent).
"""The assistant opens a ticket for a person who buys for two companies.

The Helpdesk asks a contact of several customers which one a portal ticket is for. Nobody can answer it from a conversation:
the ticket was refused, and the request left as a message to the team, with no number to give (2026-12-27). It is made with
no customer now, and the agent chooses. The ticket needs the Helpdesk, which the CI site has not: there it is NOT RUN, and
says so. `test_assistant.py` holds what the ticket is asked with, everywhere.
"""

import unittest
from unittest.mock import patch

import frappe
from frappe.tests.held_commits import HeldCommits
from frappe.tests.roles import as_role
from frappe.tests.utils import FrappeTestCase

from webshop.webshop.assistant import escalation
from webshop.webshop.tests.utils import PREFIX, portal_customer

BUYER = "wstest-two-companies@example.com"
GLAZING = f"{PREFIX} Assistant Glazing"
BAKERY = f"{PREFIX} Assistant Bakery"


class TestATicketForAPersonOfSeveralCompanies(HeldCommits, FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		if not frappe.db.exists("DocType", "HD Customer Member"):
			raise unittest.SkipTest("the Helpdesk is not installed on this site: the ticket is NOT RUN")
		super().setUpClass()
		frappe.db.set_single_value("HD Settings", "auto_set_customer_from_contact", 1)
		portal_customer(BUYER, GLAZING)
		cls.contact = frappe.db.get_value("Contact", {"email_id": BUYER})

	def in_the_helpdesk_of(self, company):
		"""The person is a contact of this company there; the company the shop knows may already be."""
		if frappe.db.exists("HD Customer", company):
			customer = frappe.get_doc("HD Customer", company)
		else:
			customer = frappe.get_doc({"doctype": "HD Customer", "customer_name": company})
			customer.flags.ignore_erpnext_sync = True
		if self.contact not in [row.contact_name for row in customer.contacts]:
			customer.append("contacts", {"contact_name": self.contact})
		customer.save(ignore_permissions=True)

	def ask(self):
		"""What the assistant's tool does once the visitor is known: they are signed in, on the account of GLAZING."""
		ctx = frappe._dict(user=BUYER, customer=GLAZING, settings=frappe._dict(), conversation=None)
		with (
			as_role(BUYER),
			patch.object(escalation, "_post_to_raven"),
			patch.object(escalation, "_notify_customer"),
			patch("frappe.sendmail"),
		):
			out = escalation.create_support_ticket(ctx, "The shutter is stuck", "Since this morning", BUYER)
		self.assertTrue(out.get("ticket"), out)
		return frappe.db.get_value("HD Ticket", out["ticket"], ["contact", "customer"])

	def test_one_company_is_named_and_two_are_left_to_the_agent(self):
		self.in_the_helpdesk_of(GLAZING)
		self.assertEqual(self.ask(), (self.contact, GLAZING))
		self.in_the_helpdesk_of(BAKERY)
		self.assertEqual(self.ask(), (self.contact, None))
