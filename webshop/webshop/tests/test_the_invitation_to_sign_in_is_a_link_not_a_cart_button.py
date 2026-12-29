# //// Neoffice — added file (no upstream equivalent). The sign-in link of a shop without a guest cart (#4319).
"""« To add to cart, please log in » leads to the sign-in page.

On a shop that refuses the cart of a visitor, the product page and the product card print a link to /login that wears the
class of the « Add to cart » button, for its look. Two scripts listen to that class. They took the link for the button:
the visitor stayed on the page, and the cart was called without an article (« update_cart() missing 1 required positional
argument: 'item_code' », 24 visitors in three days on one shop, neoffice-maintenance#4319).

Both scripts now leave the links alone. These tests read the files: no site, no browser. The click itself is played by
tests/e2e/specs/08-multi-site.spec.js.
"""

import re
import unittest
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[2] / "templates"
PRODUCT_PAGE = (TEMPLATES / "generators" / "item" / "item_add_to_cart.html").read_text(encoding="utf-8")
PRODUCT_CARD = (TEMPLATES / "includes" / "product_card.html").read_text(encoding="utf-8")
CART_SCRIPT = (TEMPLATES / "includes" / "cart_component.js").read_text(encoding="utf-8")

BUTTON_CLASS = re.compile(r"\.btn-add-to-cart(?![\w-])((?::not\([^)]*\))*)")


def listened_selectors(script):
	"""The selectors a click is listened to on, delegated (`.on('click', '…')`) or bound one by one."""
	delegated = re.findall(r"\.on\(\s*['\"]click['\"]\s*,\s*['\"]([^'\"]+)['\"]", script)
	bound = re.findall(r"querySelectorAll\(\s*['\"]([^'\"]+)['\"]", script)
	return [selector for selector in delegated + bound if BUTTON_CLASS.search(selector)]


class TestTheInvitationToSignIn(unittest.TestCase):
	def test_it_is_a_link_that_wears_the_class_of_the_button(self):
		"""What the two others rely on: the day it no longer does, they have nothing to guard."""
		for page in (PRODUCT_PAGE, PRODUCT_CARD):
			self.assertRegex(page, r'<a href="/login" class="[^"]*\bbtn-add-to-cart\b(?!-)')

	def test_the_product_page_does_not_take_it_for_the_button(self):
		self.assert_links_are_left_alone(PRODUCT_PAGE)

	def test_the_cart_script_does_not_take_it_for_the_button(self):
		self.assert_links_are_left_alone(CART_SCRIPT)

	def assert_links_are_left_alone(self, script):
		selectors = listened_selectors(script)
		self.assertTrue(
			selectors, "no click on .btn-add-to-cart is listened to any more: this test reads nothing"
		)
		for selector in selectors:
			for exclusions in BUTTON_CLASS.findall(selector):
				self.assertIn(":not(a)", exclusions, selector)
