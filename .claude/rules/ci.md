---
paths:
  - ".github/**"
---
<!-- //// Neoffice — added file (no upstream equivalent): what each workflow runs, on which ERPNext, and how a test module joins it. -->

# The CI

- **`ci.yml`** (upstream's Frappe and ERPNext; our payments and Commera fetched): every push to `version-15` and every pull request that touch
  more than `css`, `js`, `md`, `html` or `csv`, Mondays at 04:00 UTC, and by hand. Its "Run Tests" step plays the
  blocking modules one at a time and names all the red ones; "Full suite (informative)" then plays the whole app without blocking.
- **`tests.yml`** (our forks, through `bvisible/neoffice-ci`): each night, on a pull request, by hand. **`tests-16.yml`**: the same
  suite on Frappe 16, each night. **`carry-to-16.yml`** merges what is pushed here into `version-16`.
- **`fork-markers.yml`**: every push; a change to upstream's code that stays without its `//// Neoffice` marker turns it red.
- **`linters.yml`**: pull requests only.
- A test module is blocking or named in `UNTRIAGED` of `ci.yml` (a backlog: never add a new file there to go green).

> **`bench run-tests` on `prod.local` is refused by the fleet's bench** (a guard from
> incident #245: a fixture takes the default outgoing mail account). Run a module
> on the clone `prodclone.local` (`.claude/rules/python-tests.md`), and name a new one in
> `ci.yml`'s blocking list in the same commit. Since `efcf65bd61` the workflow checks itself:
> a step compares the `test_*.py` on disk with the modules the workflow names, and fails the
> pipeline on a test file nothing runs, or on a module named for a file that is gone. It caught
> nine unlisted modules the day it landed, one of them three tests that were false as well as
> invisible.

> **CI runs against *standard* ERPNext, on purpose.** Pointing it at
> `bvisible/erpnext` was tried and fails: our fork reads
> `Item.buying_standard_rate` and makes `Customer.default_currency` mandatory
> through a Custom Field and a Property Setter that belong to **no app** — they
> were created by hand on the server, and would not survive a reinstall. So the
> CI answers "does webshop hold up on a stock ERPNext"; what it cannot check is
> variant pricing by warehouse, since `get_price(..., warehouse=...)` only
> exists on our fork. That test skips itself explicitly there.
> The same goes for the cross-sell cart and catalogue tests: `needs_fork` in
> `test_cross_sell_offer.py` skips the five that need the fork's pricing guards
> and `get_price(..., warehouse=...)`; the rest of the module runs everywhere.

- **A pull request runs a third check, "Frappe Linter"** (`linters.yml`, frappe's
  semgrep rules, only on the lines a PR changes). Read it with the other two: it was red on two
  PRs while the tests were green, and it had found the two defects above plus a controller
  method named `after_save`, a hook Frappe never calls. A reviewed finding carries
  `# nosemgrep: <rule id>` with the review written next to it. Replay it locally with
  `uvx semgrep scan --config <frappe/semgrep-rules>/rules --baseline-commit origin/version-15`.

- **`ci.yml` cannot run on a working branch by hand**: it installs the frappe branch named like
  the ref (`github.base_ref || github.ref_name`), so a `workflow_dispatch` on `seo/…` dies at
  the install. Open a draft pull request against `version-15` instead.
