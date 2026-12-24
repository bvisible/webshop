---
paths:
  - "webshop/**/test_*.py"
  - "webshop/webshop/tests/**"
  - "webshop/webshop/catalogue/fixtures.py"
  - "webshop/setup/utils.py"
---
<!-- //// Neoffice — added file (no upstream equivalent): what makes a Python test of this app true, and where it may run. -->

## Testing Strategy

Two layers, and they answer different questions.

### Python tests — the endpoints

Tests are organized by module:
- **DocType Tests**: `webshop/webshop/doctype/[doctype]/test_[doctype].py`
- **Module Tests**: `webshop/webshop/[module]/test_[module].py`
- Tests follow Python unittest conventions
- Use `frappe.set_user()` to test different user contexts
- Use `frappe.get_doc()` and `.insert()` to create test data

A module runs on the clone `prodclone.local`, never on `prod.local` (the fleet's bench refuses it, and it takes the site's
outgoing mail account). "A real site" below means that clone:

```bash
bench --site prodclone.local run-tests --skip-test-records --skip-before-tests --module webshop.webshop.utils.test_discount_query
```

The two modules that decide what a customer pays carry the most tests:
`test_multi_site` (34) checks that the site's price list beats every caller's
default, that a professional site refuses an anonymous cart, and that the SQL and
ORM scoping paths never disagree — plus, throughout, that all of it degrades to
nothing on a single-site shop. `test_payment_handler` (13) covers idempotency —
one token, one charge — and who may conclude a payment, an `allow_guest`
endpoint whose id travels in a redirect URL.

> **A green test is not a test.** Before this suite was audited, six
> `test_payment_handler` cases passed while asserting nothing: two applied the
> fix to a `MagicMock` *inside the test* and checked their own line, one called
> `self.skipTest()` unconditionally, three skipped on an absent custom field.
> Read what a test asserts, not whether it is green — and read the *skipped*
> count.

> **A module that skips on an empty site is green by day and red by night.**
> `test_product_page` reads `_published_item()` and skips when the site has no published
> Website Item: the CI's fresh site has none, so the blocking step passed while the nightly
> "Tests" run, which has data, executed them and failed three times over (#399, seen only at
> night, 2026-09-13). Being in `ci.yml`'s blocking list is not enough: a module that needs a
> published item must create it (`make_test_item()` and a Website Item) instead of skipping,
> and a skip must be read as "not run", never as "passed".

> **Ask the site for its fixtures, never assume them.** `webshop.webshop.tests.utils`
> resolves the item group, price list, customer group and company at runtime.
> The upstream tests hard-code "Products", "Standard Selling" and
> "All Customer Groups" — none of which exist on a site installed in French, so
> every one of them died on a LinkValidationError before its first assertion.
> `make_test_item()` wraps ERPNext's `make_item` for the same reason.

> **A test run on a real site kills that site's outgoing email.** Any
> `bench run-tests` on `prod.local` — even a module that sends nothing, like
> `test_store_hours` — recreates Frappe's fixture Email Account
> `_Test Comm Account 1`, and it takes `default_outgoing` from the shop's real
> account. Its SMTP host is `smtp.example.com`, which does not resolve, so every
> mail after that fails: on osiris the queue held 281 Error, 108 stuck Sending
> and 41 Not Sent before this was found. `--skip-test-records` does not prevent
> it. After running tests on a real site, put the default back:
> `frappe.delete_doc_if_exists("Email Account", "_Test Comm Account 1")` then
> set `default_outgoing` on the shop's account. The symptom a customer sees is a
> modal "Incorrect Configuration / Outgoing mail server or port invalid" popped
> by a `frappe.throw` inside `frappe.sendmail` — which is why the assistant's
> escalation mails go through `_send_quietly`.

> **`--skip-test-records` is what makes the suite runnable on a real site.**
> Without it, Frappe first builds ERPNext's test records and crashes on a
> Warehouse whose company is null. And if a test record on the site is itself
> inconsistent, *every* module fails before running: an Email Account with
> `enable_automatic_linking` but no `enable_incoming` blocked the entire suite
> this way, with an error naming neither webshop nor the module under test.

> **A Single doctype survives `frappe.db.rollback()`.** Anything a test writes to
> `Webshop Settings` stays written — a test run reconfigured a live shop this
> way. Snapshot with `snapshot_webshop_settings()` and restore with
> `restore_webshop_settings()` (both in `webshop.webshop.tests.utils`).
> Same rule for `frappe.db.commit()` inside a whitelisted endpoint: it escapes
> the test rollback entirely.

> **And a polluted Single makes a Pricing Rule silently miss.**
> `get_pricing_rule_for_item` filters on the **company**. A test that creates its
> rule in `default_company()` while the code under test prices with
> `Webshop Settings.company` never sees the rule apply once the two diverge — no
> error, just an undiscounted price. They *do* diverge in
> `run-tests --app webshop`: the ERPNext-fixture modules leave
> `company = "_Test Company"` and `price_list = "_Test Price List India"` on the
> Single, which survives the rollback, while `default_company()` still answers the
> real company. A targeted-module run starts from a clean Single, so the defect
> shows **only** in the informative suite. Create the rule in the company the code
> prices in. Note too that `ensure_shop_settings()` copies `selling_price_list()`,
> which *honours* a list already set on the Single — it normalises less than it
> looks. When a failure exists only in the full-app run, push a temporary `print`
> into the test and read the CI log: the ERPNext-fixture modules die on a French
> site (no "Item Group: Products"), so no local run can reproduce it.

> **Fixtures built in `setUpClass` need a commit.** `FrappeTestCase` (v15) rolls
> back once, when the class ends (`_rollback_db`, a class cleanup), **not between
> tests**: what one test writes is still there in the next — a test asserting
> "the held orders are exactly mine" found the previous test's order
> (2026-09-26). A test that must not see its neighbours rolls itself back
> (`self.addCleanup(frappe.db.rollback)` in `setUp`), and any rollback during a
> test — its own, or one the code under test makes — takes uncommitted class
> fixtures with it: the tests then report their own data as missing. Commit at
> the end of `setUpClass`, and purge in `tearDownClass` (and again at the start
> of `setUpClass`, for whatever an interrupted run left behind); a purge deletes
> what links a document before cancelling it.

> **`frappe.enqueue` does not run inline under tests.** `is_async` stays true, so
> a rebuild triggered by `save()` is handed to a worker that may not exist. A
> test asserting on a cache must rebuild it itself — see
> `reconstruire_cache_variantes()` in `test_variant_selector.py`.

> **The CI runs some modules twice on the same site, and what one run leaves, the
> next inherits.** The blocking step runs each module on its own, then the
> informative step runs `run-tests --app webshop` on that *same* `test_site`. A
> test that writes to a fixture nobody deletes must restore it in `try/finally`
> (and commit the restore — a downstream commit escapes the rollback), and
> `setUpClass` should reset defensively. Real case: `test_quick_order` set
> `Customer.default_price_list` to the reseller list and never put it back, so
> the informative run repriced three tests at 80 instead of 100.

- **Run the assistant's tests on the clone with `--skip-test-records
  --skip-before-tests`.** On `prodclone.local` the `before_tests` hook ends the run
  with a traceback before any test (no "Ran N tests" line, only tracebacks). And
  the clone had collected 32 and 33 duplicate "Item Default" rows on two item
  groups, which makes `make_test_item` raise "Cannot set multiple Item Defaults for
  a company". They are prod data from 2023 (the clone is a copy of it), and
  `leaf_item_group()` takes the first non-group item group the database hands back,
  without an order: the group it picks, hence the duplicates it meets, changes from
  one day to the next (two other groups, 5 rows each, on 2026-10-30). Delete the
  duplicates on the clone only (keep one row per parent and company).

> **`frappe.only_for()` does nothing while a test runs on stock Frappe v15** (`flags.in_test`); the Neoffice fork dropped that
> shortcut. `test_a_decision_is_staffs_alone` was green on the clone and red on the CI (the only red module of the run) because
> the staff's decisions called it. They check the roles themselves now (`access._staff_only`). A guard of ours that a test must
> prove is written by hand; to reproduce the CI on the clone, set `frappe.flags.in_test = True` and `frappe.only_for` to a no-op
> and run the class. The other `only_for` calls of the app (assistant, holidays, multi-warehouse, Google, offline payment) are
> not provable in a test either.

> **A stand-in for the request breaks in `get_url` and in `render_template`**, which read `request.host` and
> `request.path`. The partner tests send real werkzeug requests (`EnvironBuilder`), which is also what shows the
> renderer what a program's call looks like.

> **The clone holds the whole catalogue of the shop**, so a list test that asks for "the first hundred" finds somebody
> else's products: the tests narrow the listing to their own prefix.
