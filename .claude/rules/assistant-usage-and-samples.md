---
paths:
  - "webshop/webshop/assistant/{api,engine,usage,samples,anonymise,flags,unanswered}.py"
  - "webshop/webshop/assistant/test_{usage,samples,flags,unanswered}.py"
  - "webshop/webshop/report/shop_assistant_{usage,unanswered_questions}/**"
  - "webshop/webshop/doctype/shop_assistant_{usage_day,sample,message,conversation}/**"
---
<!-- //// Neoffice — added file (no upstream equivalent): the assistant's throughput, counters, log, opinions and samples. -->

# The assistant: throughput, log and samples

**Throughput, the log and the samples** (lots C, D and E of the 2026-10-30 audit,
neoffice-maintenance#2015).

- **nginx counts before Frappe does** (`neoffice-devops`:
  `server_configs/nginx/webshop_assistant_limits.conf`, deployed to `/etc/nginx/conf.d/`
  by the update's CONFIGS sub-phase, previous file kept and put back if `nginx -t`
  refuses). A `map` gives the address as the key of two zones only for the visitor's
  endpoints (`get_config`, `send`, `leave_message`, `reset`, `rate_message`, under
  `/api/`, `/api/v1/`, `/api/v2/`, **and `/?cmd=<name>`**: Frappe
  dispatches `cmd` on any address, and the first version of the map, which read the
  address only, let 40 calls of 40 through while the API address was refused from the 22nd);
  every other request has an empty key, which nginx
  does not count. 30 a minute with a burst of 20, 6 calls at once, answered 429. No
  vhost changes: the limits are set at `http` level. Measured on the development server
  with a private nginx and on the live vhost: 21 of 60 calls pass, pages and other API
  methods are untouched, a location with a limit of its own keeps it. A test that stands
  a `return 200` in a location proves nothing: `return` runs before `limit_req`;
  use `proxy_pass`.
  **A POST to `/` is NOT counted** (neoffice-maintenance#2055, 2026-10-31). It was, for a day, because
  a body can carry `cmd` where nginx cannot read it and nobody who uses a shop posts to `/`: wrong,
  the `frappe.call` of every page posts there. The checkout sends nine at once, so the seventh
  got a 429, a dialog read "something went wrong" on every load, and the checkout's hidden
  billing-address field stayed empty (the next step then failed with "Error updating address").
  What a call asks for by its body is limited by the application (`utils/throttle.py`). The file is
  written over the live one by every update, so a fix to it reaches each instance, the ones that
  hold the old file included.
- **An answer holds a web worker for as long as the model takes, and the server has
  three.** `api.answer_slot` (a sorted set in Redis, the place taken first and checked
  after) limits the answers given at once; the default is what the workers can spare
  (`max_simultaneous`: more than half are left to the shop, 1 for up to 4 workers), and
  `assistant_max_simultaneous_answers` overrides it. A fixed 3 was tried first: eight
  visitors writing together held all three workers, the rest waited for a worker, and
  the model, asked by three at once, went past its timeout and armed the outage flag
  for the whole site. A visitor turned away gets the "busy" notice; nothing is written.
- **A naming series serialises everything that inserts under it.** The conversation was
  `CHAT-nnnnn`: the series row stays locked until the request commits, which is after
  the model answered, so every new conversation waited for the one before (8.5 s
  measured with two connections, 0.9 s once the name is random). The conversation is
  named `hash` now. Any document created on a visitor's request, before a slow call,
  must not take a series name.
- **Pages cost the database nothing they do not need to.** `user`, `guest_session` and
  `last_message_on` are indexed (Link fields are not indexed by Frappe); the month's
  token sum is kept 60 s (`engine.monthly_tokens`, `forget_monthly_tokens` in tests);
  a thread of 200 messages is closed and the next message opens a new one (every
  message loads the whole thread). The bubble asks the server for itself when a
  visitor shows up (a touch, a key, a scroll, a move) or after 6 s, not at every page
  view; one that was open on the previous page appears at once.
- **`assistant_llm_priority`** (vLLM's `priority`, a high number is served later) is sent
  only when set: the shop's endpoint accepts the field (200 with and without it), but an
  endpoint without priority scheduling refuses it.
- **Every request is counted, in Redis, by the server** (`assistant/usage.py`): received,
  answered, refused by reason (rate limit, daily limit, monthly cap, model down, too
  busy, previous message still answered, off), visitors and signed-in customers, model
  and tool calls, tokens, answer times (11 buckets, so a median and a 95th percentile
  with no list), bubbles shown, opinions. The throttle counts its own refusals
  (`on_refuse`: they happen before the endpoint runs). **Every hour** `usage.hourly`
  writes today so far, and each night `flush_finished_days` the days that are over,
  to `Shop Assistant Usage Day` (figures only, no word, no address; kept as long as
  the shop is billed from it; the answer-time buckets are columns of the row, so
  the percentiles are those of the whole day). The counters are renamed first and
  deleted only once the row is saved, so a failed write loses nothing. **`bench
  clear-cache` empties Redis** (measured on osiris: the day's counters, the outage
  flag and the rate windows all went) and every update runs it: that is why the day
  is written every hour and not at night; a clear-cache costs at most the hour that
  was running. The Assistant tab and the usage report read the same figures.
  **Use the connection's own Redis commands for a hash of integers**: Frappe's
  `cache().hgetall(name)` prefixes the name again and unpickles the values, so it
  returns nothing for a key written with `hincrby(make_key(...))`.
- **Beside each message of the log**: the language, a daily hash of the peer's address
  (the same all day, another tomorrow: it names a source without keeping an address),
  the version of the prompt (`prompt.version()`, a fingerprint of `prompt.RULES`), the
  finish reason, and **signals** for the person who reads the log
  (`injection_suspected`, `off_topic_refused`, `unanswered`, `escalated`;
  `assistant/flags.py`). They are signals, not verdicts, and they are tested against the
  battery's cases and `real_outputs.json`. **A field of a Document must not be called
  `flags`**: `doc.flags` is Frappe's own dict; the field is `signals`.
- **The visitor's opinion**: useful, not useful, report a problem, under each answer
  (`rate_message`; the answer must belong to the visitor's own conversation by the
  session, an opinion is counted when it changes). Icons are drawn, not emoji (the
  thumbs are Lucide's line paths: the Streamline set of the design system has none,
  and its clay second tone would not suit a shop that wears its own colours). The
  button's msgid is "Report a problem", not "Report": the catalogue already says
  "Rapport" (a document) for that word.
- **What the shop does not know**: the report `Shop Assistant Unanswered Questions`
  (answers marked `unanswered`, handed to the team, not useful or reported, the
  question each followed, the same question once with its count) and a weekly mail with
  the same list, **off until `assistant_weekly_digest` is ticked**.
- **The history and the samples, behind one switch the merchant ticks** (`assistant_collect_samples`;
  `samples.py`, `anonymise.py`): **off by default, and nothing is kept longer while it is off** (the conversations
  live the ninety days of the Limits section). Ticked, the merchant keeps **everything**: the full conversations
  stay for `assistant_history_days` (two years by default, the ones handed to the team never purged) and the merchant reads
  them on the desk (Shop Assistant Conversation, the Assistant tab's links, the usage and unanswered-questions
  reports: System Manager and Website Manager); and once a day the pairs of question and answer of every visitor who
  was not signed in, rated or not, become anonymised samples (emails, phones, bank and card numbers, document
  numbers and the names a visitor gave are replaced; a pair that still looks like it names somebody is left out and
  counted; a busy day is taken in batches). A sample holds the day, the language, the opinion when there is one, the
  prompt version and the two texts: no link to the conversation, no user, no cookie, no address. It has a
  retention of its own (`assistant_sample_retention_days`, 365 by default) and is not used until a person has ticked
  "approved". Every visitor, signed in or not, reads the sentence of `assistant_consent_text` under the message field
  while it is on. **The legal side is the merchant's**: they choose to tick it, their privacy policy says so (nLPD, RGPD).
  Measure first whether the prompt, the knowledge base and the battery are enough: a fine-tuning only pays if it
  beats the battery.
