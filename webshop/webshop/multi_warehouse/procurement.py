# //// Neoffice — the engine moved to Commera (commera/multi_warehouse/procurement.py, 2026-12-23).
# //// This path stays so that every hook string, desk method path (website_item_list.js), import and mock
# //// that still names it lands on the one copy: the module IS Commera's module (the same object), not a
# //// copy of its names. To remove with the last caller of the old path, when webshop leaves.

import sys  # //// Neoffice — see the note above

from commera.multi_warehouse import procurement as engine_module  # //// Neoffice — the engine's own module

sys.modules[__name__] = engine_module  # //// Neoffice — this path IS that module from now on
