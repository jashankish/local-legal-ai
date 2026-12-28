"""Contracts headed "Sec. 3." or "Paragraph 4" are read clause by clause."""

import pytest

from rag.chunking import ClauseChunker, section_heading
from rag.obligations import extract

BODY = "The Tenant shall pay rent of $1,200 within 30 days of the invoice date. "


class Chunker(ClauseChunker):
    chunk_size, chunk_overlap = 500, 50


@pytest.mark.parametrize("heading,cited", [
    ("Sec. {n}. Rent.", "Sec. {n}. Rent"),
    ("SEC. {n}. RENT.", "Sec. {n}. RENT"),
    ("Sec {n} Rent.", "Sec {n}. Rent"),
    ("Paragraph {n} Rent.", "Paragraph {n}. Rent"),
])
def test_each_clause_is_split_and_cited(heading, cited):
    text = "\n".join(f"{heading.format(n=n)} {BODY * 2}\n" for n in range(1, 5))
    chunks = Chunker().chunk_legal_document(text, {})
    assert [c["metadata"].get("section_title") for c in chunks] == [cited.format(n=n) for n in range(1, 5)]


def test_a_wrapped_cross_reference_is_not_a_heading():
    text = "Intro.\n" + BODY * 3 + "\nas set out in\nSec. 4 of the Code, which applies.\n" + BODY * 3
    assert len(Chunker().chunk_legal_document(text, {})) == 1


def test_heading_text_is_not_part_of_the_obligation():
    rows = extract([{"title": "Sec. 2. Rent", "text": "Sec. 2. Rent. " + BODY}])["obligations"]
    assert rows and not rows[0]["text"].startswith("Sec.")
    assert section_heading("Sec. 2. Rent. Tenant pays.") == "Sec. 2. Rent"
