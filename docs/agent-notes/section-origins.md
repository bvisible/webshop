<!-- //// Neoffice — added file (no upstream equivalent): the comments that said which commit brought each section of the former guide. -->

# Where the sections came from

The comments of the former guide, word for word: the commit that brought each section or changed it.

Abandoned carts:

<!-- //// Neoffice — documents 077ee1cc03 "fix(cart): un panier rappelé par email pouvait ne plus jamais se vider": an abandoned-cart reminder links the quotation, so update_cart's delete of the last-line cart raised LinkExistsError; _release_abandoned_cart_reminders now frees the reminders before the delete. -->

The category page:

<!-- //// Neoffice — new section: documents the /shop-by-category page and its fixes
(the 403 on a Select filter, gift-card/group cards leading nowhere, the useless
Condition tab, missing translations, the repeated title and lost 130px, per-card
counts, and the "Default" sort not restoring the initial order) added across
5d967ca17a, bd4341c282, bbbb6a25e4, ccce63886e, 2bafdf34c2, 4d0659d41a and
56c6de8861. -->

Store hours:

<!-- //// Neoffice — added: documents the store-hours feature as one source of truth across settings, endpoint, page, include and Builder block (a3aa43ce16 "docs: les horaires du magasin, une seule source de vérité") -->

> <!-- //// Neoffice — client name redacted for the public repo; the WordPress shop's identity is not the point, only that it started from tomorrow (35770b0c93 "chore: describe the case, never the client") -->

<!-- //// Neoffice ▼▼▼ — added: documents the public-holidays provider, the Holiday List integration, the footer/Builder block placement, and two rendering pitfalls, emoji-as-icon and transform:scale (b196bb69fb "docs(store-hours): les jours fériés, le pied de page, et deux pièges de rendu") -->

<!-- //// Neoffice ▲▲▲ -->

The shop assistant:

<!-- //// Neoffice — added: documents the usage report, nightly purge and customer-form conversations shipped with the assistant billing/retention work (84412d0bec "feat(assistant): rapport d'usage, purge de nuit, conversations sur la fiche client") -->

<!-- //// Neoffice — added: documents the fallback to the shop's selling-list Item Price when get_price's warehouse kwarg (fork-only) fails on stock ERPNext (87fd31ff01 "docs: le repli du prix de liste sur un ERPNext standard") -->

<!-- //// Neoffice — added: the answering machine section, documenting the scripted notice and the "leave a message" escalation path used when the model is unreachable or a limit is hit (814347b504 "feat(assistant): un répondeur quand le modèle tombe ou la limite est atteinte") -->

<!-- //// Neoffice — added: what a stranger can do to the assistant and what stops it (maintenance#2015, audit of 2026-10-30) -->

The quick order:

<!-- //// Neoffice — added: documents the reseller quick-order page, the server-side is_reseller() gate, and the shared add-to-cart validation path it reuses (939e007ad8 "feat(quick-order): la commande rapide des revendeurs — lot 1") -->

<!-- //// Neoffice — reworded: open to any signed-in customer and an anonymous visitor where the shop allows a guest cart, not resellers only, and each grid now has its own "add to cart" button (0928431668 "feat(quick-order): ouverte à tout le monde, et un bouton par grille") -->

<!-- //// Neoffice — documents the second upstream check found by CI (c12b9a4d5e "fix(quick-order): tarifer et sauvegarder le panier au nom du client sur ERPNext standard"): get_party_account, alongside get_item_details, blocks a portal customer's own quotation save -->

<!-- //// Neoffice — documents the price-list resolution added in 6696be727a "feat(quick-order): le prix du client, et la commande en Excel": the grid used to price at the site tariff only -->

<!-- //// Neoffice — documents the two upstream ERPNext pitfalls found while reading the CI (7fbb9e4181 "docs(quick-order): les deux pièges ERPNext standard trouvés en lisant la CI"): the mrp-read-before-assignment crash in get_price, and modules run twice on the same CI site inheriting each other's leftover fixtures -->

The reseller catalogue:

<!-- //// Neoffice — added: documents the reseller catalogue and the product sheet, whose pitfalls cost a day each (32de12e576 "feat(catalogue): lot 1 — the product sheet, a PDF made from what the page says") -->

The Python tests:

<!-- //// Neoffice — documents the _Test Comm Account 1 / default_outgoing trap found while auditing the assistant test suite (74db9a51d5 "test(assistant): la spec tourne aussi déconnectée, et repart d'une conversation neuve") -->

<!-- //// Neoffice — documents a test-suite pitfall found while auditing the suite (90baa6a45 "docs(tests): un Single pollué fait rater silencieusement une Pricing Rule"): get_pricing_rule_for_item filters on company, and a test creating its rule in default_company() while the code prices with Webshop Settings.company can silently miss the rule when the two diverge, which happens in the full `run-tests --app webshop` run because ERPNext-fixture modules leave stale values on the Single that survive rollback. -->
