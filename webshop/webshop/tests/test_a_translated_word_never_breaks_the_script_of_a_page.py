# //// Neoffice — added file (no upstream equivalent)
# Copyright (c) 2026, Neoffice and contributors
# For license information, please see license.txt

"""A word the server writes in the script of a page between quotes closes the string as soon as its translation holds that quote, and
the whole script dies: « Loading variants… » for ever on a product with sizes (30.12.2026: another app's French word had replaced ours),
and a « New address » button that opened nothing (« Type d'adresse »). `{{ _("…") | tojson }}` writes the quotes itself."""

import os
import re
import unittest

import frappe
from frappe.translate import get_all_translations

QUOTED = re.compile(r"""(['"])\{\{-?\s*_\(\s*(["'])((?:(?!\2).)+)\2\s*\)\s*-?\}\}""")
SCRIPT = re.compile(r"<script[^>]*>(.*?)</script>", re.S)
# read at every order: no word between quotes at all, whatever its translation is today
NEVER_BETWEEN_QUOTES = (
	"templates/generators/item/item_configure_grid.js",
	"templates/includes/cart/cart_address.html",
)


def quoted_words(path):
	"""(line, quote, word) of every word written between quotes in a script of this file."""
	with open(path, encoding="utf-8") as handle:
		text = handle.read()
	spans = [(0, len(text))] if path.endswith(".js") else [m.span(1) for m in SCRIPT.finditer(text)]
	for start, end in spans:
		for found in QUOTED.finditer(text, start, end):
			yield text.count("\n", 0, found.start()) + 1, found.group(1), found.group(3)


def pages():
	root = frappe.get_app_path("webshop")
	for top in ("templates", "www"):
		for folder, _folders, names in os.walk(os.path.join(root, top)):
			for name in names:
				if name.endswith((".html", ".js")):
					yield os.path.relpath(os.path.join(folder, name), root), os.path.join(folder, name)


class TestATranslatedWordNeverBreaksTheScriptOfAPage(unittest.TestCase):
	def test_the_sizes_of_a_product_and_the_new_address_write_no_word_between_quotes(self):
		for name in NEVER_BETWEEN_QUOTES:
			with self.subTest(name):
				self.assertEqual(list(quoted_words(frappe.get_app_path("webshop", *name.split("/")))), [])

	def test_no_translation_of_today_closes_the_string_it_is_written_in(self):
		words = {language: get_all_translations(language) for language in ("fr", "de", "it")}
		broken, seen = [], 0
		for name, path in pages():
			for line, quote, word in quoted_words(path):
				seen += 1
				for language, translated in words.items():
					if quote in translated.get(word, word):
						broken.append(f"{name}:{line} [{language}] {translated.get(word, word)}")
		self.assertGreater(seen, 20, "the search itself no longer finds the words")
		self.assertEqual(broken, [])
