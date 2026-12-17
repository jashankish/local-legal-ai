"""Answers can be rated by the person who asked, and only by them."""


def test_rating_an_answer(client, admin_headers):
    answer = client.post("/query", headers=admin_headers, json={"question": "Who pays the rent?"}).json()
    query_id = answer["query_id"]
    url = f"/answers/{query_id}/feedback"

    assert client.post(url, headers=admin_headers, json={"rating": "meh"}).status_code == 400
    assert client.post("/answers/nope/feedback", headers=admin_headers,
                       json={"rating": "helpful"}).status_code == 404

    client.post("/auth/register", headers=admin_headers, json={
        "username": "feedback.user", "password": "Temp-Pass-123", "must_change_password": False})
    token = client.post("/auth/login", json={"username": "feedback.user",
                                             "password": "Temp-Pass-123"}).json()["access_token"]
    other = {"Authorization": f"Bearer {token}"}
    assert client.post(url, headers=other, json={"rating": "helpful"}).status_code == 403
    assert client.get("/analytics/feedback", headers=other).status_code == 403

    before = client.get("/analytics/feedback", headers=admin_headers).json()["data"]
    assert client.post(url, headers=admin_headers, json={"rating": "helpful"}).status_code == 200
    changed = client.post(url, headers=admin_headers,
                          json={"rating": "unhelpful", "note": "  Missed the escalation clause. "})
    assert changed.json()["feedback"]["note"] == "Missed the escalation clause."

    after = client.get("/analytics/feedback", headers=admin_headers).json()["data"]
    assert after["unhelpful"] == before["unhelpful"] + 1
    assert after["helpful"] == before["helpful"], "a second rating replaces the first"
    reviewed = next(r for r in after["needs_review"] if r["query_id"] == query_id)
    assert reviewed["question"] == "Who pays the rent?"

    logged = client.get("/audit/logs?action=query.feedback", headers=admin_headers).json()["events"]
    assert logged[0]["details"] == {"rating": "unhelpful"}, "the note is not copied to the audit trail"


def test_streamed_answers_carry_an_id(client, admin_headers):
    import json

    response = client.post("/query/stream", headers=admin_headers, json={"question": "Who pays?"})
    done = next(e for e in map(json.loads, response.text.splitlines()) if e["type"] == "done")
    assert client.post(f"/answers/{done['result']['query_id']}/feedback", headers=admin_headers,
                       json={"rating": "helpful"}).status_code == 200
