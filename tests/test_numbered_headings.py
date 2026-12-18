"""Top-level "1. SERVICES" headings above "1.1" sub-clauses no longer merge into the clause before them."""

from rag import obligations
from rag.chunking import ClauseChunker, reassemble_sections

CONTRACT = """MASTER SERVICES AGREEMENT

This Agreement is made on March 3, 2026 between Northwind Logistics LLC (the "Carrier") and Acme Foods, Inc. (the "Shipper").

1. SERVICES
1.1 The Carrier shall deliver the goods within 5 business days of pickup.
1.2 The Shipper shall pay $12,500 per month.

2. Term and Termination
2.1 This Agreement begins on 1 April 2026 and continues for 24 months.
2.2 Either party may terminate on 90 days' written notice.

3. LIABILITY
Carrier's liability shall not exceed 150% of fees paid in the preceding 12 months.
"""


class Chunker(ClauseChunker):
    chunk_size, chunk_overlap = 500, 50


def read(text=CONTRACT):
    chunks = Chunker().chunk_legal_document(text, {})
    return reassemble_sections([f"{i:04d}" for i in range(len(chunks))], [c["text"] for c in chunks],
                               [c["metadata"] for c in chunks])


def test_final_plain_heading_starts_its_own_clause():
    sections = read()
    assert [s["title"] for s in sections] == [None, "1.1", "1.2", "2.1", "2.2", "3. LIABILITY"]
    assert not sections[0]["text"].rstrip().endswith("1."), "heading is not left on the preamble"
    assert sections[2]["text"].strip().endswith("per month."), "next heading is not left on the clause above"


def test_obligations_do_not_carry_the_heading_text():
    rows = obligations.extract(read())["obligations"]
    assert all(not r["text"].startswith(("SERVICES", "Term and Termination", "1.", "2.", "3.")) for r in rows)
    assert any(r["section"] == "3. LIABILITY" and r["party"] == "Carrier" for r in rows)


def test_a_wrapped_list_item_is_not_a_heading():
    text = "Intro text here.\n\n1. The Tenant shall pay rent monthly\nand keep the premises clean.\n\n2. The Landlord shall repair the roof."
    assert len(read(text)) >= 1
    assert "keep the premises clean" in " ".join(s["text"] for s in read(text))
