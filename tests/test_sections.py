"""Every passage should know which clause it came from."""

import os

import pytest

from tests.conftest import REPO_ROOT
from tests.test_api import upload


@pytest.mark.parametrize("text, heading", [
    ("Section 8. Early Termination. Tenant may terminate this Lease.", "Section 8. Early Termination"),
    ("ARTICLE IV - REPRESENTATIONS AND WARRANTIES\nThe Seller represents", "Article IV. REPRESENTATIONS AND WARRANTIES"),
    ("Section 5 Tenant shall pay all charges promptly when they fall due", "Section 5"),
    ("7. Limitation of Liability. Neither party shall be liable.", "7. Limitation of Liability"),
    ("12.3 is the clause. Nothing else", None),
    ("1. the tenant pays.", None),
    ("WHEREAS the parties wish to contract;", "Recitals"),
    ("This Agreement is entered into by and between the parties.", None),
])
def test_section_heading(client, text, heading):
    from rag.chunking import section_heading

    assert section_heading(text) == heading


def test_every_window_of_a_long_clause_is_attributed(client):
    from rag.embedder import get_embedder

    chunks = get_embedder().chunk_legal_document(
        "Preamble of the agreement.\nSection 1. Indemnity. " + "indemnify " * 600
        + "\nSection 2. Notices. In writing.")
    titles = [c["metadata"].get("section_title") for c in chunks]
    assert titles[0] is None
    assert titles.count("Section 1. Indemnity") > 1, "the long clause spans several windows"
    assert titles[-1] == "Section 2. Notices"
    assert [c["metadata"]["chunk_seq"] for c in chunks] == list(range(len(chunks)))


def test_an_uploaded_sample_cites_its_clause(client, admin_headers):
    with open(os.path.join(REPO_ROOT, "samples", "master_services_agreement.txt"), "rb") as handle:
        content = handle.read()
    body = client.post("/documents/upload", headers=admin_headers,
                       files={"file": ("sections-msa.txt", content, "text/plain")}).json()
    document_id = body["document_id"]
    try:
        from backend.app import chroma_manager

        stored = chroma_manager.collection.get(where={"document_id": document_id}, include=["metadatas"])
        titles = {m.get("section_title") for m in stored["metadatas"]}
        assert {"Section 2. Fees and Payment", "Section 4. Termination",
                "Section 8. Governing Law and Disputes"} <= titles
    finally:
        client.delete(f"/documents/{document_id}", headers=admin_headers)
