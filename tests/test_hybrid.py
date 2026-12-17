"""Keyword ranking covers what the embedding model misses."""

from rag import hybrid
from tests.test_api import upload

PASSAGES = [
    ("a-0000", "Either party may terminate on thirty days notice after a material breach.", {"source": "MSA"}),
    ("a-0001", "Vendor shall notify Customer of any security breach within seventy-two (72) hours.",
     {"source": "Licence", "matter_id": "m1"}),
    ("a-0002", "Updates and security patches are included in the annual fee.", {"source": "Licence"}),
]


def index():
    ids, documents, metadatas = zip(*PASSAGES)
    return hybrid.KeywordIndex(list(ids), list(documents), list(metadatas))


def test_ranking_stemming_synonyms_and_filters():
    built = index()
    assert built.search("How quickly must a security breach be reported?", 3)[0] == 1
    assert built.search("termination", 3) == [0]
    assert built.search("security", 3, {"matter_id": "m1"}) == [1]
    assert built.search("security", 3, {"$and": [{"source": "Licence"}, {"matter_id": {"$ne": "m1"}}]}) == [2]
    assert built.search("zebra", 3) == []


def test_fusion_prefers_what_both_rankings_like():
    assert hybrid.fuse(["a", "b", "c"], ["c", "b"])[:2] in (["b", "c"], ["c", "b"])
    assert hybrid.fuse(["a"], []) == ["a"]


def test_new_uploads_are_searchable_at_once_and_deleted_ones_gone(client, admin_headers):
    question = {"question": "What is the quokka surcharge?", "num_documents": 3}
    client.post("/query", headers=admin_headers, json=question)  # builds the index
    document_id = upload(client, admin_headers, name="quokka.txt",
                         text="Section 1. Surcharge. The quokka surcharge is $12 per visit.").json()["document_id"]
    found = client.post("/query", headers=admin_headers, json=question).json()["sources"]
    assert found[0]["document_id"] == document_id
    client.delete(f"/documents/{document_id}", headers=admin_headers)
    after = client.post("/query", headers=admin_headers, json=question).json()["sources"]
    assert document_id not in [s["document_id"] for s in after]
