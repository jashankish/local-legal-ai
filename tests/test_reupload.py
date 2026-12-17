"""Uploading the same file again refreshes it instead of adding a second copy."""

from tests.test_api import upload
from tests.test_hardening import login, register

TEXT = "Section 1. Fees. Client shall pay $100.\n\nSection 2. Term. Two (2) years from signature."


def ids(client, headers):
    return {d["id"]: d for d in client.get("/documents/list", headers=headers).json()["documents"]}


def test_the_same_file_replaces_the_earlier_copy(client, admin_headers):
    matter = client.post("/matters", headers=admin_headers,
                         json={"name": "Re-upload", "client": "Acme"}).json()["matter"]
    first = upload(client, admin_headers, name="Supply terms", text=TEXT, category="contracts").json()
    second = upload(client, admin_headers, name="Supply terms", text=TEXT, category="contracts").json()
    filed = client.post("/documents/upload", headers=admin_headers, data={"matter_id": matter["matter_id"]},
                        files={"file": ("Supply terms", TEXT.encode(), "text/plain")}).json()
    try:
        assert second["replaced_document_id"] == first["document_id"]
        assert "replaces the earlier copy" in second["message"]
        library = ids(client, admin_headers)
        assert first["document_id"] not in library and second["document_id"] in library
        assert filed["replaced_document_id"] is None, "another matter keeps its own copy"
        assert filed["document_id"] in ids(client, admin_headers)
        renamed = upload(client, admin_headers, name="Supply terms v2", text=TEXT).json()
        assert renamed["replaced_document_id"] is None, "a renamed copy may be deliberate"
        client.delete(f"/documents/{renamed['document_id']}", headers=admin_headers)
    finally:
        for response in (second, filed):
            client.delete(f"/documents/{response['document_id']}", headers=admin_headers)


def test_nobody_replaces_a_colleagues_document(client, admin_headers):
    mine = upload(client, admin_headers, name="admins.txt", text=TEXT + " Admin copy.").json()
    register(client, admin_headers, "second.uploader", "Correct-pass-1")
    token = login(client, "second.uploader", "Correct-pass-1").json()["access_token"]
    theirs = upload(client, {"Authorization": f"Bearer {token}"}, name="admins.txt", text=TEXT + " Admin copy.").json()
    try:
        assert theirs["replaced_document_id"] is None
        assert {mine["document_id"], theirs["document_id"]} <= set(ids(client, admin_headers))
    finally:
        for response in (mine, theirs):
            client.delete(f"/documents/{response['document_id']}", headers=admin_headers)
