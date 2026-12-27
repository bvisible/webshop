# //// Neoffice — added file (shop assistant, no upstream equivalent).
"""Handing a conversation to people: a word to the team, a ticket for the customer.

Raven and Helpdesk are optional on a site; both paths degrade to email when
the app or the setting is missing, and always tell the customer what was done.
"""

import re

import frappe
from frappe import _
from frappe.utils import escape_html, get_url, now_datetime, validate_email_address

from webshop.webshop.utils import throttle

# //// Neoffice — lot A of the 2026-10-30 audit: a stranger chooses the address a receipt goes to, so one address is
# //// written to a few times a day, whoever asks, and the receipt does not carry the stranger's words.
RECEIPTS_PER_ADDRESS_PER_DAY = 3


def single_email(value):
	"""One address and nothing else, or None.

	`validate_email_address` accepts a whole list ("a@x.ch, b@y.ch" comes back whole) and, in our frappe fork, an
	address with a display name; both went on as a single recipient. A visitor gives exactly one address.
	"""
	value = (value or "").strip()
	if not value or re.search(r"[\s,;<>]", value):
		return None
	return value if validate_email_address(value) else None


# //// Neoffice — a public visitor must never see the shop's mail-server error. frappe.sendmail
# //// resolves the outgoing account inline and frappe.throw's "Incorrect Configuration" when it
# //// cannot (osiris: the SMTP host does not resolve); the throw is caught, but the message it
# //// already pushed on the log still travels back to the browser as a modal. Restore the log.
def _send_quietly(**kwargs):
	"""Queue a mail; on any failure log it and leave the visitor's message log untouched."""
	saved = list(frappe.local.message_log or [])
	try:
		frappe.sendmail(**kwargs)
		return True
	except Exception:
		frappe.log_error("Shop assistant: mail not sent", frappe.get_traceback())
		return False
	finally:
		frappe.local.message_log = saved


def _team_channel(settings):
	return (settings.get("assistant_escalation_channel") or "").strip()


def _support_email(settings):
	"""Where the team is written to: the assistant's own address, else the shop's.

	`Website Settings.email` is the last resort and is asked for only when the field
	exists: it does not on a stock Frappe, where `get_single_value` raises
	"Field email does not exist" and took the whole escalation down with it.
	"""
	# //// Neoffice — was: an unguarded get_single_value("Website Settings", "email").
	# //// That field is ours, not upstream's; on a plain Frappe every escalation raised.
	for value in ((settings.get("assistant_support_email") or ""), (settings.get("store_email") or "")):
		if value.strip():
			return value.strip()
	if frappe.get_meta("Website Settings").has_field("email"):
		return frappe.db.get_single_value("Website Settings", "email")
	return None


def _customer_label(ctx, email):
	if ctx.customer:
		return frappe.db.get_value("Customer", ctx.customer, "customer_name") or ctx.customer
	return email


def _post_to_raven(channel, text):
	"""A message in a Raven channel, by its name or id; False when Raven is not there."""
	if not channel or not frappe.db.exists("DocType", "Raven Channel"):
		return False
	channel_id = channel if frappe.db.exists("Raven Channel", channel) else frappe.db.get_value("Raven Channel", {"channel_name": channel}, "name")
	if not channel_id:
		return False
	try:
		frappe.get_doc(
			{"doctype": "Raven Message", "channel_id": channel_id, "text": text, "message_type": "Text"}
		).insert(ignore_permissions=True)
		return True
	except Exception:
		frappe.log_error("Shop assistant: Raven message failed", frappe.get_traceback())
		return False


# //// Neoffice — repurposed for the answering machine's "leave a message" confirmation, sent outside the follow-ups' unsubscribe-scoped path (814347b504 "feat(assistant): an answering machine when the model is down or the limit is reached")
def _notify_customer(email, subject, message, ctx):
	"""The confirmation the visitor asked for a moment ago.

	Transactional, so it is not sent through the follow-ups' path: that one carries
	Frappe's unsubscribe scoped to the Customer, and a customer who once stopped the
	reminders was silently dropped here too (nothing queued, nothing logged). The
	mail references the conversation instead; the Customer's timeline still shows it.
	"""
	# //// Neoffice — was send_customer_email(): its Customer-scoped unsubscribe swallowed
	# //// this confirmation for a customer who had opted out of the follow-ups.
	from webshop.webshop.utils.follow_ups import outgoing_sender

	if not (ctx.user and ctx.user != "Guest"):
		# a stranger chose this address: it is not written to over and over (a signed-in customer writes to themselves)
		if throttle.hit("receipt", email.lower(), 86400) > RECEIPTS_PER_ADDRESS_PER_DAY:
			return
	conversation = ctx.conversation
	try:
		# //// Neoffice — logged straight on the Customer's timeline instead of through the follow-ups' outgoing path, whose Customer-scoped unsubscribe would otherwise swallow it (814347b504 "feat(assistant): an answering machine when the model is down or the limit is reached")
		if ctx.customer:
			frappe.get_doc(
				{
					"doctype": "Communication",
					"communication_type": "Communication",
					"communication_medium": "Email",
					"sent_or_received": "Sent",
					"subject": subject,
					"content": message,
					"sender": outgoing_sender(),
					"recipients": email,
					"reference_doctype": "Customer",
					"reference_name": ctx.customer,
				}
			).insert(ignore_permissions=True)
	except Exception:
		frappe.log_error("Shop assistant: customer notification failed", frappe.get_traceback())
	# //// Neoffice — through _send_quietly so a broken SMTP config (osiris) never bubbles frappe.throw's "Incorrect Configuration" back to the public visitor (814347b504 "feat(assistant): an answering machine when the model is down or the limit is reached")
	# the mail on its own quiet path: an SMTP error must not surface to the visitor
	_send_quietly(
		recipients=[email],
		subject=subject,
		message=message,
		reference_doctype="Shop Assistant Conversation" if conversation else None,
		reference_name=conversation.name if conversation else None,
	)


def contact_team(ctx, summary, email):
	settings = ctx.settings
	conversation = ctx.conversation
	link = get_url(f"/app/shop-assistant-conversation/{conversation.name}") if conversation else ""
	who = _customer_label(ctx, email)
	text = f"**Assistant boutique** — {escape_html(who)} ({escape_html(email)}) demande l'équipe :\n{escape_html(summary)}\n{link}"
	channel_done = _post_to_raven(_team_channel(settings), text)
	support = _support_email(settings)
	if support:
		# //// Neoffice — through _send_quietly, same SMTP-failure guard as the customer confirmation below (814347b504 "feat(assistant): an answering machine when the model is down or the limit is reached")
		_send_quietly(
			recipients=[support],
			# //// Neoffice — msgids were French, now English (house rule); the French screen is unchanged, served by the translation catalogue.
			subject=_("Shop assistant: {0} is asking for the team").format(who),
			message=text.replace("\n", "<br>"),
			reference_doctype="Shop Assistant Conversation" if conversation else None,
			reference_name=conversation.name if conversation else None,
		)
	if conversation:
		conversation.status = "Escalated"
		conversation.escalated_to = "Team"
		conversation.escalation_note = summary
	# //// Neoffice — msgids were French, now English (house rule); the French screen is unchanged, served by the translation catalogue.
	_notify_customer(
		email,
		_("Your request has been passed to the team"),
		# //// Neoffice — was: "...passed to our team: “{summary}”...". The receipt went to an address the visitor chose, from the shop's domain, carrying the visitor's words (lot A of the 2026-10-30 audit)
		_("Hello,<br><br>Your request has been passed to our team. Someone will get back to you shortly at this address.<br><br>{0}").format(
			frappe.db.get_single_value("Website Settings", "app_name") or ""
		),
		ctx,
	)
	return {
		"escalated": True,
		"via": "raven" if channel_done else ("email" if support else "none"),
		"note": _("La demande est transmise à l'équipe ; elle recontactera le client à {0}. Dis-le lui, sans promettre de délai précis.").format(email),
	}


def create_support_ticket(ctx, subject, description, email):
	settings = ctx.settings
	conversation = ctx.conversation
	if not frappe.db.exists("DocType", "HD Ticket"):
		out = contact_team(ctx, f"{subject} — {description}", email)
		out["note"] = _("Pas de helpdesk sur cette boutique : la demande est partie à l'équipe par message.")
		return out
	team = (settings.get("assistant_helpdesk_team") or "").strip()
	ticket = frappe.get_doc(
		{
			"doctype": "HD Ticket",
			# //// Neoffice — msgid was French, now English (house rule); the French screen is unchanged, served by the translation catalogue.
			"subject": subject or _("Request from the shop assistant"),
			"description": escape_html(description).replace("\n", "<br>"),
			"raised_by": email,
			# //// Neoffice — no `customer` here: the Helpdesk names it from the visitor's contact (its own HD Customer, never ERPNext's Customer, 231ad396f5). Naming the account they buy on chose for a person of several companies, and one their contact is not in was refused.
			"agent_group": team if team and frappe.db.exists("HD Team", team) else None,
			"via_customer_portal": 1,
			# //// Neoffice — Helpdesk 16.4 dropped the check above for `source`, « Email » unless told: the visitor then got the acknowledgement of a mail nobody sent. Each version ignores the other's key; the check goes when the fleet has left Frappe 15.
			"source": "Portal",
		}
	)
	ticket.flags.ignore_permissions = True
	# //// Neoffice — the Helpdesk refuses a portal ticket of a contact of several customers until one is chosen, and here nobody can: the request then left as a mere message to the team. With this flag of our Helpdesk the ticket is made with no customer and the agent chooses.
	ticket.flags.nobody_to_ask = True
	try:
		ticket.insert()
	except Exception:
		frappe.log_error("Shop assistant: ticket creation failed", frappe.get_traceback())
		out = contact_team(ctx, f"{subject} — {description}", email)
		out["note"] = _("Le ticket n'a pas pu être créé ; la demande est partie à l'équipe par message.")
		return out
	if conversation:
		conversation.status = "Escalated"
		conversation.escalated_to = "Helpdesk"
		conversation.helpdesk_ticket = ticket.name
		conversation.escalation_note = subject
	_post_to_raven(
		_team_channel(settings),
		f"**Assistant boutique** — ticket {ticket.name} ouvert pour {escape_html(_customer_label(ctx, email))} : {escape_html(subject)}",
	)
	# //// Neoffice — msgids were French, now English (house rule); the French screen is unchanged, served by the translation catalogue.
	_notify_customer(
		email,
		_("Your request {0} has been registered").format(ticket.name),
		# //// Neoffice — was: "Your request “{subject}” has been registered under number {ticket}": the visitor's words again, to an address the visitor chose (lot A of the 2026-10-30 audit)
		_("Hello,<br><br>Your request has been registered under number {0}. Our team is handling it and will reply to you at this address.").format(
			ticket.name
		),
		ctx,
	)
	return {
		"escalated": True,
		"ticket": ticket.name,
		"note": _("Le ticket {0} est ouvert au nom du client ; l'équipe lui répondra par email. Donne-lui le numéro.").format(ticket.name),
	}
