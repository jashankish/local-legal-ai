"""Matters organise documents and scope questions; they never restrict access."""

import pytest

from tests.test_api import upload


def create_matter(api, headers, **fields):
    response = api.post("/matters", headers=headers, json={"name": "Matter", **fields})
    assert response.status_code == 201, response.text
    return response.json()["matter"]


def chunk_matters(document_id):
    from backend.app import chroma_manager

    results = chroma_manager.collection.get(where={"document_id": document_id}, include=["metadatas"])
    return {m.get("matter_id") for m in results["metadatas"]}


def ask(client, headers, question, matter_id=None):
    response = client.post("/query", headers=headers,
                           json={"question": question, "matter_id": matter_id, "num_documents": 10})
    assert response.status_code == 200, response.text
    return response.json()


def test_matter_records(client, admin_headers):
    first = create_matter(client, admin_headers, name="Acme acquisition", client="Acme Corp")
    second = create_matter(client, admin_headers, name="Beta dispute")
    assert first["status"] == "open" and first["document_count"] == 0
    assert int(second["reference"][2:]) == int(first["reference"][2:]) + 1

    clash = client.post("/matters", headers=admin_headers,
                        json={"name": "Dup", "reference": first["reference"].lower()})
    assert clash.status_code == 409
    for bad in ({"name": "  "}, {"name": "x", "reference": "../etc"},
                {"name": "x", "opened_date": "yesterday"}):
        assert client.post("/matters", headers=admin_headers, json=bad).status_code == 400, bad

    updated = client.patch(f"/matters/{second['matter_id']}", headers=admin_headers,
                           json={"status": "closed", "client": "Beta LLC"}).json()["matter"]
    assert (updated["status"], updated["client"], updated["name"]) == ("closed", "Beta LLC", "Beta dispute")

    listed = client.get("/matters", headers=admin_headers).json()["matters"]
    ids = [m["matter_id"] for m in listed]
    assert ids.index(first["matter_id"]) < ids.index(second["matter_id"]), "open matters come first"

    for matter in (first, second):
        assert client.delete(f"/matters/{matter['matter_id']}", headers=admin_headers).status_code == 200
    assert client.delete(f"/matters/{first['matter_id']}", headers=admin_headers).status_code == 404


def test_filing_retags_passages_and_scopes_questions(client, admin_headers):
    matter = create_matter(client, admin_headers, name="Scoped")
    other = create_matter(client, admin_headers, name="Elsewhere")
    inside = upload(client, admin_headers, name="scoped-inside.txt").json()["document_id"]
    outside = upload(client, admin_headers, name="scoped-outside.txt").json()["document_id"]
    try:
        filed = client.patch(f"/documents/{inside}", headers=admin_headers,
                             json={"matter_id": matter["matter_id"]})
        assert filed.status_code == 200, filed.text
        assert filed.json()["document"]["matter_id"] == matter["matter_id"]
        assert chunk_matters(inside) == {matter["matter_id"]}

        scoped = ask(client, admin_headers, "What is the termination notice period?", matter["matter_id"])
        assert {s["document_id"] for s in scoped["sources"]} == {inside}
        unscoped = ask(client, admin_headers, "What is the termination notice period?")
        assert {inside, outside} <= {s["document_id"] for s in unscoped["sources"]}
        empty = ask(client, admin_headers, "What is the termination notice period?", other["matter_id"])
        assert empty["sources"] == []

        # A matter with documents is closed rather than deleted.
        assert client.delete(f"/matters/{matter['matter_id']}", headers=admin_headers).status_code == 409

        removed = client.patch(f"/documents/{inside}", headers=admin_headers, json={"matter_id": None})
        assert removed.json()["document"]["matter_id"] is None
        assert chunk_matters(inside) == {None}
    finally:
        for document_id in (inside, outside):
            client.delete(f"/documents/{document_id}", headers=admin_headers)


def test_workspace_rolls_up_documents_terms_and_questions(client, admin_headers):
    matter = create_matter(client, admin_headers, name="Workspace")
    document_id = upload(client, admin_headers, name="workspace.txt").json()["document_id"]
    try:
        client.patch(f"/documents/{document_id}", headers=admin_headers,
                     json={"matter_id": matter["matter_id"]})
        ask(client, admin_headers, "What is the termination notice period?", matter["matter_id"])
        ask(client, admin_headers, "Which question was asked outside the matter?")

        workspace = client.get(f"/matters/{matter['matter_id']}", headers=admin_headers).json()
        assert [d["id"] for d in workspace["documents"]] == [document_id]
        assert workspace["matter"]["document_count"] == 1
        assert workspace["key_terms"], "terms are extracted from the matter's passages"
        assert [q["question"] for q in workspace["recent_questions"]] == [
            "What is the termination notice period?"]
        assert client.get("/matters/nope", headers=admin_headers).status_code == 404
    finally:
        client.delete(f"/documents/{document_id}", headers=admin_headers)


def test_upload_into_a_matter_and_closed_matters_take_nothing(client, admin_headers):
    matter = create_matter(client, admin_headers, name="Upload target")
    body = client.post("/documents/upload", headers=admin_headers,
                       files={"file": ("into-matter.txt", b"Section 1. Rent is due monthly.", "text/plain")},
                       data={"matter_id": matter["matter_id"]}).json()
    document_id = body["document_id"]
    try:
        assert chunk_matters(document_id) == {matter["matter_id"]}
        client.patch(f"/matters/{matter['matter_id']}", headers=admin_headers, json={"status": "closed"})
        refused = client.post("/documents/upload", headers=admin_headers,
                              files={"file": ("late.txt", b"Section 1. Late.", "text/plain")},
                              data={"matter_id": matter["matter_id"]})
        assert refused.status_code == 400 and "closed" in refused.json()["detail"]
        unknown = client.post("/query", headers=admin_headers,
                              json={"question": "rent?", "matter_id": "nope"})
        assert unknown.status_code == 404
    finally:
        client.delete(f"/documents/{document_id}", headers=admin_headers)


def test_reconcile_recovers_the_assignment_from_the_passages(client, admin_headers):
    from backend import registry, store
    from backend.app import chroma_manager

    matter = create_matter(client, admin_headers, name="Recoverable")
    document_id = upload(client, admin_headers, name="recover.txt").json()["document_id"]
    try:
        client.patch(f"/documents/{document_id}", headers=admin_headers,
                     json={"matter_id": matter["matter_id"]})
        store.execute("DELETE FROM documents WHERE document_id = ?", (document_id,))
        registry.reconcile(chroma_manager.collection)
        assert registry.get(document_id)["matter_id"] == matter["matter_id"]
    finally:
        client.delete(f"/documents/{document_id}", headers=admin_headers)


def test_only_admins_maintain_matters_and_owners_file_documents(client, admin_headers):
    matter = create_matter(client, admin_headers, name="Permissions")
    client.post("/auth/register", headers=admin_headers, json={
        "username": "matters.user", "password": "Temp-Pass-123", "must_change_password": False})
    token = client.post("/auth/login", json={"username": "matters.user",
                                             "password": "Temp-Pass-123"}).json()["access_token"]
    user = {"Authorization": f"Bearer {token}"}
    document_id = upload(client, admin_headers, name="admin-owned.txt").json()["document_id"]
    try:
        assert client.get("/matters", headers=user).status_code == 200
        assert client.post("/matters", headers=user, json={"name": "x"}).status_code == 403
        assert client.patch(f"/documents/{document_id}", headers=user,
                            json={"matter_id": matter["matter_id"]}).status_code == 403
    finally:
        client.delete(f"/documents/{document_id}", headers=admin_headers)


def test_inbox_matter_folders(client, admin_headers, tmp_path):
    from backend import registry
    from backend.app import ingest_document
    from backend.folder_watcher import FolderWatcher

    matter = create_matter(client, admin_headers, name="Inbox", reference="INB-7")
    good = tmp_path / "matters" / "inb-7" / "contracts"
    bad = tmp_path / "matters" / "missing-ref"
    good.mkdir(parents=True)
    bad.mkdir(parents=True)
    (good / "filed.txt").write_text("Section 1. The fee is $100 per month.")
    (bad / "orphan.txt").write_text("Section 1. Orphaned.")

    watcher = FolderWatcher(str(tmp_path), ingest_document)
    assert watcher.scan_once(require_stable=False) == {"processed": 1, "failed": 1, "waiting": 0}

    record = next(d for d in registry.all_documents() if d["filename"] == "filed.txt")
    try:
        assert (record["matter_id"], record["category"]) == (matter["matter_id"], "contracts")
        error = (tmp_path / "failed" / "orphan.txt.error.txt").read_text()
        assert "missing-ref" in error
    finally:
        client.delete(f"/documents/{record['id']}", headers=admin_headers)
