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


def test_wrapped_cross_references_do_not_start_clauses():
    wrapped = ("MASTER SUPPLY AGREEMENT\n\n"
               "Section 1. Orders. Supplier shall fill each order in accordance with\n"
               "Section 4 of the Quality Manual, unless cancelled as described in\n"
               "Section 2 below.\n\n"
               "Section 2. Cancellation. The fee is set out in\n"
               "Article 3 and is payable at a rate not exceeding\n"
               "2.5 Million dollars, as adjusted under clause\n"
               "4.1 hereof.\n\n"
               "Section 3. Fees. Buyer shall pay $500.")
    chunks = Chunker().chunk_legal_document(wrapped, {})
    assert [c["metadata"].get("section_title") for c in chunks] == [
        None, "Section 1. Orders", "Section 2. Cancellation", "Section 3. Fees"]


def test_parties_amounts_and_periods_in_a_distribution_agreement():
    path = os.path.join(os.path.dirname(FIXTURE), "distribution_agreement.txt")
    with open(path, encoding="utf-8") as handle:
        chunks = Chunker().chunk_legal_document(handle.read(), {})
    sections = reassemble_sections([f"{i:04d}" for i in range(len(chunks))], [c["text"] for c in chunks],
                                   [c["metadata"] for c in chunks])
    rows = {r["text"]: r for r in obligations.extract(sections)["obligations"]}
    purchase = rows["The Distributor shall purchase goods worth at least €250,000 in each contract year."]
    assert (purchase["party"], purchase["amounts"]) == ("Distributor", ["€250,000"])
    assert rows["The Distributor shall pay each invoice within sixty days."]["periods"] == ["sixty days"]
    rebate = next(r for text, r in rows.items() if text.startswith("A rebate"))
    assert rebate["amounts"] == ["GBP 4,500.00"] and rebate["periods"] == ["twelve months"]
    assert rows["The Agreement shall renew automatically."]["party"] is None, "the agreement is not a party"


def _titles(text):
    return [c["metadata"].get("section_title") for c in Chunker().chunk_legal_document(text, {})]


def test_more_ways_of_numbering_clauses():
    body = "Text of the clause that follows its heading."
    styles = {
        "paren": ("1) Definitions", "2) Term", "3) Payment", ["1. Definitions", "2. Term", "3. Payment"]),
        "bracketed": ("(1) DEFINITIONS", "(2) TERM", "(3) PAYMENT", ["(1) DEFINITIONS", "(2) TERM", "(3) PAYMENT"]),
        "sign": ("§ 1 Definitions", "§ 2 Term", "§ 3 Payment", ["§ 1 Definitions", "§ 2 Term", "§ 3 Payment"]),
        "roman": ("I. DEFINITIONS", "II. TERM", "III. PAYMENT", ["I. DEFINITIONS", "II. TERM", "III. PAYMENT"]),
        "markdown": ("## 1. Definitions", "## 2. Term", "## 3. Payment", ["1. Definitions", "2. Term", "3. Payment"]),
        "words": ("Article One - Definitions", "Article Two - Term", "Article Three - Payment",
                  ["Article One. Definitions", "Article Two. Term", "Article Three. Payment"]),
    }
    for name, (a, b, c, expected) in styles.items():
        text = f"AGREEMENT\n\n{a}\n{body}\n\n{b}\n{body}\n\n{c}\n{body}\n"
        assert _titles(text) == [None] + expected, name


def test_section_sign_contract_fixture():
    with open(os.path.join(os.path.dirname(FIXTURE), "consulting_agreement.txt"), encoding="utf-8") as handle:
        titles = _titles(handle.read())
    assert titles == [None, "§ 1 Services", "§ 2 Fees and Payment", "§ 3 Confidentiality",
                      "§ 4 Term and Termination", "§ 5 Governing Law"]


def test_contracts_headed_clause_n_are_read_clause_by_clause():
    text = ("SUPPLY AGREEMENT\n\nClause 1 Definitions\nTerm means the period of this agreement.\n\n"
            "Clause 2 Fees\nThe Client shall pay $500 each month.\n\n"
            "CLAUSE 3. TERMINATION\nEither party may end this agreement.\n\n"
            "Clause 4 of the Quality Manual\nwraps and is not a heading in this sentence.")
    chunks = Chunker().chunk_legal_document(text, {})
    titles = [c["metadata"].get("section_title") for c in chunks]
    assert titles[:4] == [None, "Clause 1. Definitions", "Clause 2. Fees", "Clause 3. TERMINATION"], titles


def test_lettered_clauses_with_titles_are_cited_by_letter():
    assert section_heading("(a) Payment. Client shall pay Provider.") == "(a) Payment"
    assert section_heading("(c) the Tenant shall pay rent.") is None


SCHEDULED = """SERVICES AGREEMENT

Section 1. Fees
The Customer shall pay the Supplier $500 per month.

Section 2. Liability
The Supplier's total liability shall not exceed $1,000.

Schedule A
The Supplier will provide hosting by 15 March 2027.

EXHIBIT B - SERVICE LEVELS
The Supplier shall respond within 4 hours.
"""


def test_schedules_and_exhibits_are_not_part_of_the_clause_above():
    chunks = Chunker().chunk_legal_document(SCHEDULED, {})
    sections = reassemble_sections([f"{i:04d}" for i in range(len(chunks))], [c["text"] for c in chunks],
                                   [c["metadata"] for c in chunks])
    assert [s["title"] for s in sections] == [None, "Section 1. Fees", "Section 2. Liability",
                                              "Schedule A", "Exhibit B. SERVICE LEVELS"]
    rows = {(r["section"], r["party"]) for r in obligations.extract(sections)["obligations"]}
    assert ("Schedule A", "Supplier") in rows
    assert ("Section 2. Liability", "Supplier") in rows
    assert section_heading("Annex 3 Pricing\nFees apply.") == "Annex 3. Pricing"


def test_a_wrapped_reference_to_a_schedule_is_not_a_heading():
    text = ("1. Fees\nPayment is due as set out in\nSchedule A shall apply to all fees.\n\n"
            "2. Term\nThis runs two years.\n")
    sections = Chunker()._split_by_legal_sections("\n" + text)
    assert not any(s.startswith("Schedule A") for s in sections)


def _sections(text):
    chunks = Chunker().chunk_legal_document(text, {})
    return reassemble_sections([f"{i:04d}" for i in range(len(chunks))], [c["text"] for c in chunks],
                               [c["metadata"] for c in chunks])


def test_bold_markdown_headings_are_clauses_without_the_asterisks():
    sections = _sections(
        "**EMPLOYMENT AGREEMENT**\n\nMade on 1 March 2027 between Acme Ltd (\"Employer\") and Jane Doe (\"Employee\").\n\n"
        "**1. Duties**\nThe Employee shall devote full time to the role.\n\n"
        "**2. Salary**\nThe Employer shall pay the Employee £60,000 per annum.\n\n"
        "**3. Notice**\nEither party may end this Agreement on three (3) months' notice.\n")
    assert [s["title"] for s in sections][1:] == ["1. Duties", "2. Salary", "3. Notice"]
    assert all("**" not in s["text"] for s in sections)
    found = obligations.extract(sections)["obligations"]
    assert [row["section"] for row in found if row["section"]] == ["1. Duties", "2. Salary", "3. Notice"]


def test_unnumbered_capitalised_headings_are_clauses():
    sections = _sections(
        "LEASE\n\nPAYMENT OF RENT\nTenant shall pay rent of $2,500 on the first day of each month.\n\n"
        "SECURITY DEPOSIT\nLandlord shall hold a deposit of $5,000.\n\n"
        "QUIET ENJOYMENT\nLandlord may not enter the premises without 24 hours notice.\n")
    assert [s["title"] for s in sections][1:] == ["Payment of Rent", "Security Deposit", "Quiet Enjoyment"]
    rows = obligations.extract(sections)["obligations"]
    assert rows[0]["section"] == "Payment of Rent" and rows[0]["amounts"] == ["$2,500"]


TITLE_CASE = """Consulting Agreement

This Agreement is made between Acme Corp. (the "Client") and Jo Smith (the "Consultant").

Services
The Consultant shall provide the services described in Schedule 1.

Payment Terms
The Client shall pay $5,000 per month within 30 days of invoice.

Confidentiality
The Consultant shall keep all Client information confidential.

Governing Law
This Agreement is governed by the laws of Ontario.
"""


def test_unnumbered_title_case_headings_are_clauses():
    chunks = Chunker().chunk_legal_document(TITLE_CASE, {})
    assert [c["metadata"].get("section_title") for c in chunks] == [
        None, "Services", "Payment Terms", "Confidentiality", "Governing Law"]
    sections = reassemble_sections([f"{i:04d}" for i in range(len(chunks))], [c["text"] for c in chunks],
                                   [c["metadata"] for c in chunks])
    found = obligations.extract(sections)
    row = next(r for r in found["obligations"] if "$5,000" in r["text"])
    assert (row["party"], row["section"], row["text"].startswith("The Client")) == ("Client", "Payment Terms", True)


def test_a_few_capitalised_lines_are_not_headings():
    text = "Notice\n\nJo Smith\nAcme Corp\n\nPlease note that the Client shall pay on time.\n\nSigned\nJo"
    chunks = Chunker().chunk_legal_document(text, {})
    assert len(chunks) == 1 and "section_title" not in chunks[0]["metadata"]
