---
paths:
  - "webshop/webshop/assistant/*.py"
  - "webshop/public/js/assistant.js"
  - "webshop/public/scss/webshop_assistant.scss"
  - "webshop/webshop/doctype/shop_assistant_{conversation,message}/**"
  - "webshop/webshop/utils/{throttle,test_throttle}.py"
  - "webshop/webshop/tests/test_assistant_links.py"
---
<!-- //// Neoffice — added file (no upstream equivalent): the chat bubble: its tools, its limits, what a stranger can do to it. -->

### The shop assistant

`webshop/webshop/assistant/` is the chat bubble's whole brain: `api.py` (three
public endpoints, identity from the session only), `engine.py` (the agent
loop: system prompt, memory, last turns, at most four rounds of tools),
`tools.py` (the toolbox — and the whole of it), `prompt.py` (French, the model
reads it), `llm.py` (any OpenAI-compatible endpoint; Nora's by default),
`escalation.py` (Raven, email, Helpdesk ticket, each with a fallback). Settings
live on the Assistant tab of Webshop Settings; conversations are
`Shop Assistant Conversation` with their `Shop Assistant Message` rows and the
tokens each turn cost.

> **A tool never takes an identity as an argument.** `get_my_orders` reads
> `frappe.session.user`, resolves the customer through `get_party` (the cart's
> own path) and returns "sign in" to a guest. `get_order(number)` filters on
> that customer too: somebody else's order is "not found". Results are explicit
> dicts — what a tool does not name, the model never sees; there is no path to
> a purchase price or a valuation.

> **The model is scripted in tests, never called.** `test_assistant.py`
> replaces `llm.complete` with a fake and `api.settings()` with an in-memory
> copy of Webshop Settings: no `tabSingles` write, which on a shared site
> waited on another suite's lock until it timed out. A real answer from Nora
> was checked by hand on osiris (hours, products with prices and links, the
> customer's order).

> **Descriptions and returned texts of tools are French, the code is
> English.** The model reads the former; nobody else reads the latter in
> French (RULE #00 and the `nora-engine` rule, same split).

The Assistant tab shows the month (`usage_stats`); the report
`Shop Assistant Usage` (by day or by customer, with the estimated cost from
`assistant_token_price`) is what the service is billed from. A nightly job
(`purge_old_conversations`) forgets conversations older than
`assistant_retention_days`, except the escalated ones. A conversation shows
under its Customer's connections. `tests/e2e/specs/08-assistant.spec.js`
exercises the bubble against the real model, and skips when the switch is off.

> **`get_product_info_for_website` raises on stock ERPNext** (it passes
> `warehouse=` to `get_price`, a keyword only our fork knows). The product
> tools fall back to the Item Price of the shop's selling list — a price the
> shop published, never a buying list — so the CI's fresh site and a shop on a
> plain ERPNext still get a price.

> **`HD Ticket.customer` links to Helpdesk's own `HD Customer`, not to
> ERPNext's Customer.** Setting the ERPNext name made the insert fail on
> `LinkValidationError`; the ticket now only carries it when an HD Customer of
> that name exists, and falls back to a message to the team when the ticket
> cannot be created at all.

**The answering machine.** When the model fails (timeout, 503, nothing
configured), or the visitor's daily limit or the shop's monthly cap is reached,
`send` does not apologise and stop: it answers with a scripted notice (the
merchant's `assistant_offline_message`, the store's opening status from
`store_hours`, an invitation) and the widget shows a form whose text reaches
the team through `leave_message` → `escalation.contact_team`, with no model
involved: Raven, support email, confirmation to the visitor, conversation
Escalated. A failure arms a 120 s outage flag in Redis (`OUTAGE_KEY`) so the
next visitors get the notice at once instead of a 25 s wait, and `get_config`
carries the notice from the first screen. The "Talk to the team" link opens
that form directly. A signed-in visitor is written to at the session's address
whatever the form says; a guest must give a valid one.

**What a stranger can do to the assistant, and what stops it** (lot A of the
2026-10-30 audit, neoffice-maintenance#2015). Every line below was a measured defect.

- **Calls are counted per connection, not per header.** `utils/throttle.py` reads
  the LAST `X-Forwarded-For` entry. Frappe's `rate_limit` reads the first, which a
  caller writes wherever nginx appends (`$proxy_add_x_forwarded_for`, what the
  shop vhosts of the domain script used to carry): 25 requests out of 25 went
  through a limit of 20. `get_config` (every page asks), `send`, `leave_message`
  and `reset` go through it. Behind a CDN that nginx does not unwrap the last
  entry is the CDN's: handle the real address in nginx first.
- **One message at a time per visitor** (`conversation_lock`: a Redis key per user
  or guest cookie, ending by itself after 120 s). The second of two parallel sends
  raised `TimestampMismatchError`, and `send` took every exception for a dead
  model: the shop-wide outage flag went up and everybody got the notice.
- **Only `llm.ModelUnavailable` arms the outage flag.** `llm.complete` turns every
  transport, status and parsing failure into it. Any other exception is logged and
  that visitor gets the notice with the way to the team; the next ones are served.
- **Budgets exist by default.** Visitor 20 a day, signed-in customer 100 a day,
  3,000,000 tokens a month when the merchant sets none (an empty cap used to mean
  no cap), 300 messages an hour for the whole site (reason `busy`), 150 sends a day
  per connection. A visitor with no cookie gets a fresh conversation each call, so
  only the site-wide and per-connection ceilings bind a flood.
- **What the browser sends is not trusted.** The guest cookie must be a uuid4
  (`_guest_session`); `page_route` must be the route of a page the shop serves
  (`clean_route`: it is written in the SYSTEM prompt, where a sentence speaks with
  the system's voice); the bubble links only paths of this shop (`safeHref`: never
  `//host`, never another origin).
- **The bubble asks the server with its own `fetch`, never `frappe.call`.** On a
  429 `frappe.call` never calls its error callback (only `always` fires) and pops
  a Frappe dialog over the shop's page: the visitor stayed on "typing…" for ever.
  `assistant.js` `api()` always ends, with the message or an error carrying
  `status` and `responseJSON`; `test_assistant_links.py` runs the real file under
  Node. The glyph (`icon()`) is one svg with no size of its own: the stylesheet
  sizes it (30px button, 22px header), `currentColor` inks it.
- **The team's door is not a mail relay.** One address, not a list
  (`escalation.single_email`: `validate_email_address` returns `a@x,b@y` whole);
  a stranger's address gets 3 receipts a day; receipts do not quote the visitor.

**What it answers, and how that is measured** (lot B of the 2026-10-30 audit,
neoffice-maintenance#2019).

- **The prompt names what is not the shop** (`prompt.py`): recipes, translation,
  rewriting and summaries, maths exercises, code, poems and jokes, medical, legal
  and financial advice, even short, polite or "in a game"; and what stays the
  shop's although it looks close (a pie tin, a cookbook, the total of three
  items, a gift). "Only this shop" alone left the first group to the model's
  taste: a sentence translated 3 times out of 4, "17 × 23" answered 2 of 2, a text
  rewritten 2 of 2. The rules cost about 350 tokens a model call.
- **The language is found by code**, not asked of the model
  (`prompt.visitor_language`: the function words of English, German and Italian,
  French by default) and told to it. A reminder in the prompt was not enough:
  German visitors were still refused in French 4 times out of 9.
- **A tool's description is read by the model and copied into its answers.**
  `get_order` gave a real order number as its example and the model offered it to a
  visitor with no order. A description carries a format, never a number.
