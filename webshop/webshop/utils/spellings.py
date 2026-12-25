# //// Neoffice — added file (no upstream equivalent)
"""A word typed in the shop finds it in every way it is written: « roesti » finds « Rösti » and « Rœsti », « muller » « Müller ».

The rule is the theme's (`neoffice_theme.spellings`), the one of the desk and of the till. Each search of the shop asks for
the text as typed, as before, and for the records named here. Without the theme there are none: the shop searches as it did.
"""


def _rule():
	try:
		from neoffice_theme import spellings
	except ImportError:
		return None
	return spellings


def written_otherwise(doctype, text, fields):
	"""The names of the records that write ``text`` another way than typed in one of ``fields``; [] when there are none."""
	rule = _rule()
	return rule.other_records(doctype, text, fields) if rule else []


def anywhere(doctype, text, fields):
	"""The ``or_filters`` of a text looked for in any of ``fields``."""
	typed = [[field, "like", f"%{text}%"] for field in fields]
	names = written_otherwise(doctype, text, fields)
	return [*typed, ["name", "in", names]] if names else typed


def page_script():
	"""The address of the same rule for a page that narrows its own list (`window.neoffice.spellings`); None without the theme."""
	rule = _rule()
	return rule.page_script() if rule else None
