"""Document and model text can't turn into links, images or LaTeX in the app."""

import re

from frontend import safe_markdown

HOSTILE = r"See ![x](http://evil.example/a.png), \![y](http://evil.example/b) and [z][1] for $5 to $9"
_LINK_SYNTAX = re.compile(r"!?\[[^\]]*\]\s*[\(\[]")


def test_links_and_images_are_inert_in_answers_and_quotes():
    for rendered in (safe_markdown.answer(HOSTILE), safe_markdown.plain(HOSTILE)):
        assert not _LINK_SYNTAX.search(rendered) and "[" not in rendered and "$" not in rendered


def test_answers_keep_their_formatting_and_quotes_show_as_written():
    assert safe_markdown.answer("**Yes.**\n- one [1]") == "**Yes.**\n- one &#91;1]"
    assert safe_markdown.plain("a_b *c* <d> & #e") == "a&#95;b &#42;c&#42; &lt;d&gt; &amp; &#35;e"
