"""Key dates export as a calendar file that calendar applications accept."""

from datetime import datetime

from rag.ics import to_ics
from tests.test_api import upload

LEASE = ("Section 1. Term. The lease commences on April 1, 2027 and ends on March 31, 2032. "
         "Tenant shall give notice by September 30, 2031.")


def test_events_are_folded_escaped_and_stable():
    entry = {"date": "2028-02-29", "document_id": "d", "filename": "a.txt", "section": "Section 1. Term",
             "text": "Pay; notify, and renew — " * 6}
    text = to_ics([entry, entry], "Dates", datetime(2026, 1, 2, 3, 4, 5))
    assert text.count("BEGIN:VEVENT") == 1, "the same date is listed once"
    assert "DTSTART;VALUE=DATE:20280229" in text and "DTEND;VALUE=DATE:20280301" in text
    assert "Pay\\; notify\\, and renew" in text.replace("\r\n ", "")
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    assert to_ics([entry], "Dates", datetime(2026, 1, 2, 3, 4, 5)) == text


def test_download_for_a_document(client, admin_headers):
    document_id = upload(client, admin_headers, name="dated-lease.txt", text=LEASE).json()["document_id"]
    try:
        response = client.get(f"/documents/{document_id}/key-dates.ics", headers=admin_headers)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/calendar")
        assert "attachment" in response.headers["content-disposition"]
        assert "DTSTART;VALUE=DATE:20270401" in response.text
        assert client.get("/documents/nope/key-dates.ics", headers=admin_headers).status_code == 404
        assert client.get("/matters/nope/key-dates.ics", headers=admin_headers).status_code == 404
        assert client.get(f"/documents/{document_id}/key-dates.ics").status_code in (401, 403)
    finally:
        client.delete(f"/documents/{document_id}", headers=admin_headers)
