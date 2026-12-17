"""Contracts headed "ARTICLE IV" with "4.1" sub-clauses are read clause by clause."""

import os

from rag import obligations
from rag.chunking import ClauseChunker, reassemble_sections, section_heading

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "license_agreement.txt")


class Chunker(ClauseChunker):
    chunk_size, chunk_overlap = 500, 50


def read():
    with open(FIXTURE, encoding="utf-8") as handle:
        chunks = Chunker().chunk_legal_document(handle.read(), {})
    return reassemble_sections([f"{i:04d}" for i in range(len(chunks))], [c["text"] for c in chunks],
                               [c["metadata"] for c in chunks])


def test_each_sub_clause_is_its_own_passage_with_its_heading():
    titles = [section["title"] for section in read()]
    assert titles == [None, "1.1", "1.2", "2.1 Grant", "2.2 Restrictions", "3.1 License Fee", "3.2 Taxes",
                      "4.1 Term", "4.2 Termination for Cause", "4.3 Effect", "5.1", "6.1"]
    assert read()[3]["text"].startswith("ARTICLE II — GRANT OF LICENSE 2.1 Grant."), "no text is dropped"


def test_obligations_from_that_style():
    found = obligations.extract(read())
    rows = {(r["party"], r["type"], r["section"]) for r in found["obligations"]}
    assert ("Licensee", "Obligation", "3.1 License Fee") in rows
    assert ("Licensor", "Prohibition", "5.1") in rows, "all-capitals liability wording is read"
    assert not any(r["text"].startswith("ARTICLE") for r in found["obligations"])
    assert [d["date"] for d in found["key_dates"]] == ["2027-03-03", "2030-03-02"]


def test_headings_in_other_styles():
    assert section_heading("ARTICLE III — FEES AND PAYMENT") == "Article III. FEES AND PAYMENT"
    assert section_heading("7. Limitation of Liability. Neither party...") == "7. Limitation of Liability"
    assert section_heading("12.5 percent of revenue is retained.") is None
