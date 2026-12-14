from __future__ import annotations

from .conftest import EMPLOYEE, HR, ask, login


def _new_conversation(client, headers, title: str | None = None) -> dict:
    response = client.post(
        "/api/conversations",
        headers=headers,
        json={"title": title} if title else {},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_chat_without_conversation_id_creates_persistent_thread(client):
    body = ask(client, EMPLOYEE, "How many paternity leave days do I get?")
    assert body["conversation_id"]
    assert body["message_id"]

    detail = client.get(
        f"/api/conversations/{body['conversation_id']}", headers=EMPLOYEE
    )
    assert detail.status_code == 200
    messages = detail.json()["messages"]
    assert len(messages) == 2
    assert messages[0]["role"] == "user"
    assert messages[0]["content"] == "How many paternity leave days do I get?"
    assert messages[1]["role"] == "assistant"
    assert messages[1]["trace_id"] == body["trace_id"]
    assert messages[1]["citations"] == body["citations"]


def test_conversation_crud_and_stable_ordering(client):
    headers = login(client, "aarav.sharma@example.com")
    first = ask(client, headers, "How many paternity leave days do I get?")

    detail = client.get(f"/api/conversations/{first['conversation_id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["messages"][0]["role"] == "user"

    # Continue the same thread explicitly.
    second = client.post(
        "/api/chat",
        headers=headers,
        json={
            "question": "What about annual leave?",
            "conversation_id": first["conversation_id"],
        },
    )
    assert second.status_code == 200
    assert second.json()["conversation_id"] == first["conversation_id"]

    detail = client.get(f"/api/conversations/{first['conversation_id']}", headers=headers).json()
    roles = [message["role"] for message in detail["messages"]]
    assert roles == ["user", "assistant", "user", "assistant"]
    timestamps = [message["created_at"] for message in detail["messages"]]
    assert timestamps == sorted(timestamps)

    renamed = client.patch(
        f"/api/conversations/{first['conversation_id']}",
        headers=headers,
        json={"title": "Renamed thread"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Renamed thread"

    listed = client.get("/api/conversations", headers=headers)
    assert listed.status_code == 200
    ids = [row["id"] for row in listed.json()["conversations"]]
    assert first["conversation_id"] in ids

    archived = client.patch(
        f"/api/conversations/{first['conversation_id']}",
        headers=headers,
        json={"status": "archived"},
    )
    assert archived.status_code == 200
    active = client.get("/api/conversations", headers=headers).json()["conversations"]
    assert first["conversation_id"] not in [row["id"] for row in active]

    deleted = client.delete(
        f"/api/conversations/{first['conversation_id']}", headers=headers
    )
    assert deleted.status_code == 204
    assert (
        client.get(f"/api/conversations/{first['conversation_id']}", headers=headers).status_code
        == 404
    )


def test_cross_user_conversation_access_is_denied(client):
    owner = login(client, "aarav.sharma@example.com")
    other = login(client, "john.carter@example.com")

    body = ask(client, owner, "What is the meal limit in Bengaluru?")
    conversation_id = body["conversation_id"]

    assert (
        client.get(f"/api/conversations/{conversation_id}", headers=other).status_code == 404
    )
    assert (
        client.patch(
            f"/api/conversations/{conversation_id}",
            headers=other,
            json={"title": "hijacked"},
        ).status_code
        == 404
    )
    assert (
        client.delete(f"/api/conversations/{conversation_id}", headers=other).status_code
        == 404
    )
    denied_chat = client.post(
        "/api/chat",
        headers=other,
        json={"question": "What is the meal limit?", "conversation_id": conversation_id},
    )
    assert denied_chat.status_code == 404


def test_ceo_cannot_access_individual_conversations(client):
    ceo = login(client, "rohan.mehta@example.com")
    assert client.get("/api/conversations", headers=ceo).status_code == 403


def test_hr_has_own_conversations_only_but_can_review_traces(client):
    employee = login(client, "aarav.sharma@example.com")
    hr = login(client, "priya.nair@example.com")

    body = ask(client, employee, "How many paternity leave days do I get?")
    # HR cannot open the employee's chat thread...
    assert (
        client.get(f"/api/conversations/{body['conversation_id']}", headers=hr).status_code
        == 404
    )
    # ...but HR may audit the trace for HR operations.
    trace = client.get(f"/api/traces/{body['trace_id']}", headers=hr)
    assert trace.status_code == 200
