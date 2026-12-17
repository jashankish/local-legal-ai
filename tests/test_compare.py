"""Version comparison must report the edits that were actually made."""

from tests.test_obligations import upload_sample


def by_title(changes, name):
    return next(c for c in changes if name in (c["new_title"] or c["old_title"] or ""))


def test_page_markers_are_not_part_of_a_clause(client):
    from rag.chunking import reassemble_sections

    sections = reassemble_sections(
        ["d-0000", "d-0001"], ["[Page 1] COMMERCIAL LEASE", "Section 1. Rent is due [Page 2] monthly."],
        [{"section_num": 0}, {"section_num": 1}])
    assert [s["text"] for s in sections] == ["COMMERCIAL LEASE", "Section 1. Rent is due monthly."]


def test_a_revised_lease(client, admin_headers):
    old = upload_sample(client, admin_headers, "sources/commercial_lease.txt", "cmp-old.txt")
    new = upload_sample(client, admin_headers, "versions/commercial_lease_revised.txt", "cmp-new.txt")
    try:
        response = client.get(f"/compare?base={old}&other={new}", headers=admin_headers)
        assert response.status_code == 200, response.text
        body = response.json()
        changes = body["changes"]
        assert body["summary"] == {"changed": 2, "added": 1, "removed": 1, "unchanged": 8}

        rent = by_title(changes, "Base Rent")
        assert rent["figures"] == {"removed": ["$18,900", "3%"], "added": ["$19,750", "4%"]}
        assert {"op": "added", "text": "$19,750"} in rent["segments"]
        assert by_title(changes, "Early Termination")["figures"]["added"] == ["six (6) months"]
        assert by_title(changes, "Parking")["status"] == "added"
        assert by_title(changes, "Use")["status"] == "removed"
        renumbered = by_title(changes, "Governing Law")
        assert renumbered["status"] == "unchanged", "renumbering alone is not a change"
        assert (renumbered["old_title"], renumbered["new_title"]) == (
            "Section 10. Governing Law", "Section 9. Governing Law")

        similar = client.get(f"/documents/{old}/similar", headers=admin_headers).json()["similar"]
        assert similar[0]["document_id"] == new

        assert client.get(f"/compare?base={old}&other={old}", headers=admin_headers).status_code == 400
        assert client.get(f"/compare?base={old}&other=nope", headers=admin_headers).status_code == 404
    finally:
        for document_id in (old, new):
            client.delete(f"/documents/{document_id}", headers=admin_headers)


def test_the_suggested_pair_is_the_two_drafts(client, admin_headers):
    from tests.test_api import upload

    lease = ("Section 1. Premises. Landlord leases Suite 900 at Harbour Point to Tenant for offices.\n\n"
             "Section 2. Rent. Tenant shall pay base rent of $7,000 per month.")
    first = upload(client, admin_headers, name="harbour-lease.txt", text=lease).json()["document_id"]
    second = upload(client, admin_headers, name="harbour-lease-v2.txt",
                    text=lease.replace("$7,000", "$7,500")).json()["document_id"]
    try:
        suggestion = client.get("/compare/suggested", headers=admin_headers).json()
        assert (suggestion["base"], suggestion["other"]) == (first, second), "earlier upload first"
    finally:
        for document_id in (first, second):
            client.delete(f"/documents/{document_id}", headers=admin_headers)
