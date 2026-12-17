"""Show text from documents and the model in Streamlit without it acting as Markdown.

A document (or an answer steered by one) containing `![](http://...)` would
make the reader's browser call that server: a leak from a product whose point
is that nothing leaves the machine. "$" would also turn amounts into LaTeX.

Replacements are HTML entities: they display as the character but are never
read as Markdown syntax, even after a backslash already in the text.
"""

import re

_ANSWER = {"[": "&#91;", "$": "&#36;"}
_PLAIN = {**_ANSWER, "\\": "&#92;", "`": "&#96;", "*": "&#42;", "_": "&#95;", "]": "&#93;", "<": "&lt;",
          ">": "&gt;", "#": "&#35;", "~": "&#126;", "|": "&#124;"}


def _replace(text: str, table: dict) -> str:
    return re.sub("[" + re.escape("".join(table)) + "]", lambda match: table[match.group(0)], text)


def answer(text: str) -> str:
    """A model's answer: lists and emphasis still format; links and images don't."""
    return _replace(text or "", _ANSWER)


def plain(text: str) -> str:
    """Titles, excerpts and other quoted text: shown exactly as written."""
    # "&" first, so the entities added afterwards survive.
    return _replace((text or "").replace("&", "&amp;"), _PLAIN)
