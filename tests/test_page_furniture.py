"""Running headers and page numbers don't end up inside clauses."""

import pymupdf

from rag.enhanced_document_processor import EnhancedDocumentProcessor
from rag.page_furniture import strip_running_lines

HEADER = "ACME CONFIDENTIAL - Services Agreement v3"


def test_headers_and_page_numbers_are_removed_from_a_pdf():
    bodies = [
        ["SERVICES AGREEMENT", "Section 2. Fees. Client shall pay a monthly fee of $5,000 within"],
        ["thirty (30) days of each invoice.", "Section 3. Term. Two (2) years."],
        ["Section 4. Notices. All notices must be in writing."],
    ]
    document = pymupdf.open()
    for number, lines in enumerate(bodies, start=1):
        page = document.new_page()
        page.insert_text((72, 30), HEADER)
        for row, line in enumerate(lines):
            page.insert_text((72, 90 + 18 * row), line)
        page.insert_text((250, 800), f"Page {number} of 3")

    text = EnhancedDocumentProcessor().process_document(document.tobytes(), "a.pdf", "application/pdf", {})["text"]
    assert text.count(HEADER) == 1, "kept once, in case it says something"
    assert "Page 1 of 3" not in text and "Page 3 of 3" not in text
    flat = " ".join(text.replace("[Page 2]", "").split())
    assert "within thirty (30) days" in flat


def test_real_content_is_left_alone():
    clauses = [f"Section {n}. Fees.\nClient pays item {n}.\nMore about item {n}." for n in range(1, 6)]
    assert strip_running_lines(clauses)[0].startswith("Section 1. Fees."), "headings are never removed"
    two = ["Schedule of Fees\nalpha\nbeta", "Schedule of Fees\ngamma\ndelta"]
    assert strip_running_lines(two) == two, "two pages are not enough to call a line a header"
    assert strip_running_lines(["only page\n1"]) == ["only page\n1"]
    assert strip_running_lines(["a clause\n- 1 -", "another\n- 2 -"]) == ["a clause", "another"]
