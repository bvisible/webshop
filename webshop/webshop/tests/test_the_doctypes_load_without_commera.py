# //// Neoffice — added file (no upstream equivalent)
"""An update migrates a bench BEFORE it installs the apps the bench lacks. Frappe deletes, at the end of a migrate, every
DocType whose controller does not import: none of the webshop's may need Commera to load."""

import importlib
import pathlib
import sys
import unittest
from unittest.mock import patch

import webshop

PACKAGE = pathlib.Path(webshop.__file__).parent


def get_controllers() -> list[str]:
	"""The module of each DocType of the app, and of each class it puts over another app's DocType."""
	folder = PACKAGE / "webshop" / "doctype"
	own = [path.stem for path in folder.glob("*/*.json") if path.with_suffix(".py").exists()]
	over = [path.stem for path in (folder / "override_doctype").glob("*.py") if path.stem != "__init__"]
	return [f"webshop.webshop.doctype.{name}.{name}" for name in sorted(own)] + [
		f"webshop.webshop.doctype.override_doctype.{name}" for name in sorted(over)
	]


class TestTheDoctypesLoadWithoutCommera(unittest.TestCase):
	def test_no_controller_needs_commera_to_load(self):
		controllers = get_controllers()
		self.assertIn("webshop.webshop.doctype.website_item.website_item", controllers)
		kept = {
			name: module
			for name, module in sys.modules.items()
			if name.split(".")[0] not in ("webshop", "commera")
		}
		# None in sys.modules: Python then answers « No module named commera », as on a bench without the app.
		with patch.dict(sys.modules, {**kept, "commera": None}, clear=True):
			for controller in controllers:
				with self.subTest(controller=controller):
					try:
						importlib.import_module(controller)
					except ImportError as error:
						self.fail(f"{controller}: {error}")
