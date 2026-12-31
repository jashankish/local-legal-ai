"""The obligations table must report what the sample agreements actually say."""

import os

from tests.conftest import REPO_ROOT


def upload_sample(client, headers, path, name):
    with open(os.path.join(REPO_ROOT, "samples", path), "rb") as handle:
        content = handle.read()
    body = client.post("/documents/upload", headers=headers,
                       files={"file": (name, content, "text/plain")}).json()
    return body["document_id"]


def row(rows, fragment):
    return next(r for r in rows if fragment in r["text"])


def test_sentences_keep_company_suffixes(client):
    from rag.obligations import split_sentences

    assert split_sentences("Meridian Data Partners Inc. Shall pay. Acme Co. must too; "
                           "U.S. law applies.") == [
        "Meridian Data Partners Inc. Shall pay.", "Acme Co. must too;", "U.S. law applies."]


def test_sentences_keep_times_and_more_abbreviations(client):
    from rag.obligations import split_sentences

    assert split_sentences("Delivery shall occur by 5:00 p.m. Eastern Time on the due date. "
                           "The Buyer shall pay Acme L.L.C. Promptly. Prof. Lee shall attend.") == [
        "Delivery shall occur by 5:00 p.m. Eastern Time on the due date.",
        "The Buyer shall pay Acme L.L.C. Promptly.", "Prof. Lee shall attend."]


def test_at_will_is_not_a_duty_and_receiving_is_a_right(client):
    from rag.obligations import extract

    result = extract([{"title": None, "text": "Employment is at will. The Employee will receive "
                                              "an option to buy 10 shares over four (4) years."}])
    assert [(r["type"], r["party"]) for r in result["obligations"]] == [("Right", "Employee")]


def test_the_sample_lease(client, admin_headers):
    document_id = upload_sample(client, admin_headers, "sources/commercial_lease.txt", "obl-lease.txt")
    try:
        response = client.get(f"/documents/{document_id}/obligations", headers=admin_headers)
        assert response.status_code == 200, response.text
        body = response.json()
        rows = body["obligations"]

        rent = row(rows, "pay base rent")
        assert (rent["party"], rent["type"], rent["category"]) == ("Tenant", "Obligation", "Payment")
        assert rent["amounts"] == ["$18,900"] and rent["section"] == "Section 3. Base Rent"
        assert rent["document_id"] == document_id and rent["filename"] == "obl-lease.txt"

        assert row(rows, "Base rent increases")["rates"] == ["3%"]
        exit_right = row(rows, "Tenant may terminate")
        assert exit_right["type"] == "Right" and exit_right["section"] == "Section 8. Early Termination"
        assert {"nine (9) months", "four (4) months"} <= set(exit_right["periods"])
        assert row(rows, "may not assign")["type"] == "Prohibition"
        assert row(rows, "return the deposit")["party"] == "Landlord"

        assert [d["date"] for d in body["key_dates"]] == ["2025-01-15", "2025-04-01", "2030-03-31"]
        assert body["governing_law"] == ["State of Texas"]
        assert not any("entered into" in r["text"] for r in rows)
    finally:
        client.delete(f"/documents/{document_id}", headers=admin_headers)


def test_a_matter_combines_its_documents(client, admin_headers):
    matter = client.post("/matters", headers=admin_headers, json={"name": "Obligations"}).json()["matter"]
    ids = [upload_sample(client, admin_headers, "master_services_agreement.txt", "obl-msa.txt"),
           upload_sample(client, admin_headers, "employment_agreement.txt", "obl-emp.txt")]
    try:
        for document_id in ids:
            client.patch(f"/documents/{document_id}", headers=admin_headers,
                         json={"matter_id": matter["matter_id"]})
        body = client.get(f"/matters/{matter['matter_id']}/obligations", headers=admin_headers).json()
        assert {r["document_id"] for r in body["obligations"]} == set(ids)
        assert row(body["obligations"], "monthly retainer")["party"] == "Client"
        assert row(body["obligations"], "In no event")["type"] == "Prohibition"
        assert [d["date"] for d in body["key_dates"]] == ["2025-02-03", "2025-03-01"]
        assert client.get("/documents/nope/obligations", headers=admin_headers).status_code == 404
        assert client.get("/matters/nope/obligations", headers=admin_headers).status_code == 404
    finally:
        for document_id in ids:
            client.delete(f"/documents/{document_id}", headers=admin_headers)


def test_decimal_and_abbreviated_amounts_keep_their_figures():
    from rag.legal_insights import MONEY
    found = {text: MONEY.findall(text) for text in
             ["$1.5 million", "£1.2m", "$2.5M.", "$500k", "USD 1.25 billion", "$1,200.50", "$5 per month"]}
    assert found["$1.5 million"] == ["$1.5 million"]
    assert found["£1.2m"] == ["£1.2m"]
    assert found["$2.5M."] == ["$2.5M"]
    assert found["$500k"] == ["$500k"]
    assert found["USD 1.25 billion"] == ["USD 1.25 billion"]
    assert found["$1,200.50"] == ["$1,200.50"]
    assert found["$5 per month"] == ["$5"]


def test_ordinal_dates_become_key_dates_and_obliged_is_a_duty():
    from rag.obligations import extract
    result = extract([{"title": "Payment", "text": (
        "Customer is obliged to pay by March 3rd, 2027. "
        "Supplier shall deliver on the 15th of June, 2027 or on 4th July 2027.")}])
    assert [d["date"] for d in result["key_dates"]] == ["2027-03-03", "2027-06-15", "2027-07-04"]
    assert result["obligations"][0]["type"] == "Obligation"
    assert result["obligations"][0]["party"] == "Customer"


def test_day_first_slash_dates_are_key_dates_when_unambiguous():
    from rag.obligations import extract
    result = extract([{"title": "Delivery", "text": (
        "Supplier shall deliver by 31/12/2027. Customer shall pay by 03/04/2027.")}])
    # 31/12 can only be day first; 03/04 keeps the US reading it always had.
    assert [d["date"] for d in result["key_dates"]] == ["2027-03-04", "2027-12-31"]


def test_abbreviated_months_and_commaless_dates_are_key_dates():
    from rag.obligations import extract

    sections = [{"title": "Dates", "text": (
        "Supplier shall deliver by Dec. 31, 2027. Customer shall pay by 5 Sept 2027. "
        "Buyer shall collect on March 3 2027. Tenant shall vacate by Sept. 1, 2027.")}]
    assert [d["date"] for d in extract(sections)["key_dates"]] == [
        "2027-03-03", "2027-09-01", "2027-09-05", "2027-12-31"]


def test_dotted_dates_are_read_day_first():
    from rag.obligations import extract
    result = extract([{"title": "Term", "text": (
        "The lease commences 01.02.2027 and ends 31.01.2029. Version 4.2.1 of the manual applies.")}])
    assert [d["date"] for d in result["key_dates"]] == ["2027-02-01", "2029-01-31"]


def test_every_written_out_number_is_read_as_a_period():
    from rag.legal_insights import DURATION
    for word in ("sixteen", "seventeen", "nineteen", "twenty-one"):
        assert DURATION.findall(f"Payment is due within {word} days of invoice."), word


def test_amounts_written_with_the_currency_after_the_figure():
    from rag.obligations import extract
    result = extract([{"title": "Fees", "text": (
        "The Customer shall pay 5,000 dollars on signing and 2.5 million euros on completion. "
        "Liability is capped at 750 GBP.")}])
    amounts = [a for row in result["obligations"] for a in row["amounts"]]
    assert amounts == ["5,000 dollars", "2.5 million euros", "750 GBP"]


def test_hyphenated_periods_and_notice_in_hours():
    from rag.obligations import extract
    result = extract([{"title": "Notice", "text": (
        "A late fee of 5% applies after a five-day grace period. "
        "Landlord may enter the Premises on 24 hours' notice. "
        "Tenant must cure any breach within the 30-day cure period. "
        "Either party may end this Agreement on ninety (90)-day written notice.")}])
    periods = [p for row in result["obligations"] for p in row["periods"]]
    assert periods == ["five-day", "24 hours", "30-day", "ninety (90)-day"]
    assert any(row["text"].startswith("Landlord may enter") for row in result["obligations"])


def test_working_days_and_continental_number_formats():
    from rag.obligations import extract
    result = extract([{"title": "Terms", "text": (
        "The Employee is entitled to 20 working days of paid leave. "
        "Supplier shall deliver within ten (10) banking days. "
        "Fees of EUR 1.200,50 shall be paid. "
        "Licensee shall pay $1,000,000.00. "
        "Tenant shall pay $2,000. Landlord shall refund CHF 3.500 later.")}])
    rows = result["obligations"]
    assert [p for r in rows for p in r["periods"]] == ["20 working days", "ten (10) banking days"]
    assert [a for r in rows for a in r["amounts"]] == ["EUR 1.200,50", "$1,000,000.00", "$2,000", "CHF 3.500"]


def test_amounts_with_spaced_or_apostrophe_thousands():
    from rag.obligations import extract
    result = extract([{"title": "Fees", "text": (
        "The Customer shall pay \u20ac1 500 on signing. "
        "Supplier shall refund CHF 1'200 and 12\u00a0345\u00a0678 EUR later.")}])
    amounts = [a for row in result["obligations"] for a in row["amounts"]]
    assert amounts == ["\u20ac1 500", "CHF 1'200", "12 345 678 EUR"]


def test_other_dollar_and_currency_markers_are_kept():
    from rag.obligations import extract
    result = extract([{"title": "Fees", "text": (
        "The Client shall pay A$3,000 on signing. Provider shall refund 4,000 NZD and \u00a5500,000 later. "
        "Buyer shall pay C$12.5k and US$1,000.")}])
    amounts = [a for row in result["obligations"] for a in row["amounts"]]
    assert amounts == ["A$3,000", "4,000 NZD", "\u00a5500,000", "C$12.5k", "US$1,000"]


def test_a_sentence_that_starts_with_the_clause_title_keeps_it():
    from rag.obligations import extract

    result = extract([{"title": "Liability", "text": "Liability is capped at USD 2.5 million. "
                                                     "Liability. The Supplier shall insure the Goods."}])
    assert [r["text"] for r in result["obligations"]] == [
        "Liability is capped at USD 2.5 million.", "The Supplier shall insure the Goods."]


def test_prohibitions_and_rights_without_shall_or_must_are_read():
    from rag.obligations import extract

    cases = {
        "The Tenant is not permitted to keep pets on the Premises.": ("Tenant", "Prohibition"),
        "The Employee is prohibited from working for a competitor.": ("Employee", "Prohibition"),
        "The Employee is forbidden from soliciting clients.": ("Employee", "Prohibition"),
        "The Supplier agrees not to disclose Confidential Information.": ("Supplier", "Prohibition"),
        "The Seller undertakes not to sell the Goods to any third party.": ("Seller", "Prohibition"),
        "The Company has the right to terminate on 30 days notice.": ("Company", "Right"),
        "The Tenant is permitted to keep one cat for 12 months.": ("Tenant", "Right"),
    }
    for text, (party, kind) in cases.items():
        rows = extract([{"title": "Terms", "text": text}])["obligations"]
        assert [(r["party"], r["type"]) for r in rows] == [(party, kind)], text


def test_is_to_and_are_to_are_duties_but_not_interpretation_language():
    from rag.obligations import extract
    result = extract([{"title": "Royalties", "text": (
        "The Licensee is to pay royalties of 5% quarterly. "
        "The Sellers are to deliver the Goods within 10 days. "
        "This clause is to be construed under the laws of Ohio. "
        "The purpose of the fund is to the benefit of staff.")}])
    rows = {r["text"]: r for r in result["obligations"]}
    assert rows["The Licensee is to pay royalties of 5% quarterly."]["type"] == "Obligation"
    assert rows["The Licensee is to pay royalties of 5% quarterly."]["party"] == "Licensee"
    assert rows["The Sellers are to deliver the Goods within 10 days."]["type"] == "Obligation"
    assert not any("construed" in t and r["type"] == "Obligation" for t, r in rows.items())
    assert not any("benefit of staff" in t for t in rows)


def test_category_follows_the_sentence_not_the_clause_heading():
    from rag.obligations import extract
    sections = [
        {"title": "Term and Termination", "text": (
            "Each party agrees to keep Confidential Information secret for five (5) years after termination. "
            "Provider shall not subcontract without Client's prior written consent. "
            "Either party may terminate upon ninety (90) days' written notice. "
            "Provider shall deliver the reports.")},
    ]
    rows = {r["text"][:20]: r["category"] for r in extract(sections)["obligations"]}
    assert rows["Each party agrees to"] == "Confidentiality"
    assert rows["Provider shall not s"] == "Restriction"
    assert rows["Either party may ter"] == "Termination"
    # nothing in the sentence: the heading decides
    assert rows["Provider shall deliv"] == "Termination"


def test_prohibition_naming_no_topic_is_a_restriction_not_the_heading():
    from rag.obligations import extract
    sections = [{"title": "Payment", "text": (
        "Licensee shall not, at any time, reverse engineer the Software. "
        "Licensee shall pay the fees monthly.")}]
    rows = {r["text"][:14]: r["category"] for r in extract(sections)["obligations"]}
    assert rows["Licensee shall"] in ("Restriction", "Payment")
    by = {r["text"]: r["category"] for r in extract(sections)["obligations"]}
    assert by["Licensee shall not, at any time, reverse engineer the Software."] == "Restriction"
    assert by["Licensee shall pay the fees monthly."] == "Payment"


def test_paid_leave_is_not_a_payment(client):
    from rag.obligations import extract

    result = extract([{"title": None, "text": "The Employee shall be entitled to twenty (20) days of paid "
                                              "leave per year. The Buyer shall be paid within 10 days."}])
    assert [r["category"] for r in result["obligations"]] == ["Other", "Payment"]


def test_has_to_and_needs_to_are_duties_but_not_when_negated():
    from rag.obligations import extract
    cases = {
        "The Consultant needs to submit reports every quarter.": ("Consultant", "Obligation"),
        "The Tenant has to vacate the premises on termination.": ("Tenant", "Obligation"),
        "The Seller has to sign the closing certificate.": ("Seller", "Obligation"),
    }
    for text, (party, kind) in cases.items():
        rows = extract([{"title": "Terms", "text": text}])["obligations"]
        assert [(r["party"], r["type"]) for r in rows] == [(party, kind)], text
    for text in ("The Tenant does not have to repaint the walls.", "Nobody doesn't need to attend."):
        assert not extract([{"title": "Terms", "text": text}])["obligations"], text


def test_day_of_month_dates_are_key_dates():
    from rag.obligations import extract

    sections = [{"title": "Dates", "text": (
        "Tenant shall vacate on or before the 1st day of March, 2027. "
        "Buyer shall pay on the 15th day of June 2027.")}]
    result = extract(sections)
    assert [d["date"] for d in result["key_dates"]] == ["2027-03-01", "2027-06-15"]
    assert result["obligations"][0]["dates"] == ["1st day of March, 2027"]
