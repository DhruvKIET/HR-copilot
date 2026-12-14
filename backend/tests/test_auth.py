from __future__ import annotations

import uuid

from app.core.config import settings

from .conftest import CEO, EMPLOYEE, HR, ask, login


def _email(prefix: str) -> str:
    return f"{prefix}.{uuid.uuid4().hex[:10]}@example.com"


def _admin_headers(client):
    return login(client, "maya.iyer@example.com")


def test_login_me_and_logout(client):
    headers = login(client, "aarav.sharma@example.com")

    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "aarav.sharma@example.com"
    assert me.json()["role"] == "employee"

    bad = client.post(
        "/api/auth/login",
        json={"email": "aarav.sharma@example.com", "password": "wrong-password"},
    )
    assert bad.status_code == 401

    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_self_registration_can_be_disabled(client, monkeypatch):
    monkeypatch.setattr(settings, "allow_self_registration", False)
    response = client.post(
        "/api/auth/register",
        json={
            "name": "New Hire",
            "email": _email("new.hire"),
            "password": "Secret123!",
            "region": "US",
            "department": "Support",
            "role": "ceo",  # ignored even when enabled
        },
    )
    assert response.status_code == 403
    assert "disabled" in response.json()["detail"].lower()


def test_health_exposes_registration_flags(client):
    body = client.get("/api/health").json()
    assert body["registration_enabled"] is True
    assert body["registration_requires_invite"] is False


def test_registration_invite_code_is_enforced(client, monkeypatch):
    monkeypatch.setattr(settings, "allow_self_registration", True)
    monkeypatch.setattr(settings, "registration_invite_code", "INVITE-123")

    payload = {
        "name": "Invited Hire",
        "email": _email("invited.hire"),
        "password": "Secret123!",
        "region": "US",
        "department": "Support",
    }
    missing = client.post("/api/auth/register", json=payload)
    assert missing.status_code == 403
    assert "invite code" in missing.json()["detail"].lower()

    wrong = client.post("/api/auth/register", json={**payload, "invite_code": "wrong"})
    assert wrong.status_code == 403

    accepted = client.post("/api/auth/register", json={**payload, "invite_code": "INVITE-123"})
    assert accepted.status_code == 201, accepted.text
    assert accepted.json()["user"]["role"] == "employee"


def test_registration_always_forces_employee_role(client, monkeypatch):
    monkeypatch.setattr(settings, "allow_self_registration", True)
    email = _email("new.hire")
    response = client.post(
        "/api/auth/register",
        json={
            "name": "New Hire",
            "email": email,
            "password": "Secret123!",
            "region": "US",
            "department": "Support",
            "role": "ceo",
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["user"]["role"] == "employee"
    assert body["user"]["region"] == "US"
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == email

    duplicate = client.post(
        "/api/auth/register",
        json={
            "name": "New Hire",
            "email": email,
            "password": "Secret123!",
            "region": "US",
            "department": "Support",
        },
    )
    assert duplicate.status_code == 409

    global_region = client.post(
        "/api/auth/register",
        json={
            "name": "Global Hire",
            "email": _email("global.hire"),
            "password": "Secret123!",
            "region": "GLOBAL",
            "department": "Support",
        },
    )
    assert global_region.status_code == 422


def test_admin_and_hr_manage_users(client):
    employee_headers = login(client, "aarav.sharma@example.com")
    assert client.get("/api/users", headers=employee_headers).status_code == 403

    ceo_headers = login(client, "rohan.mehta@example.com")
    assert client.get("/api/users", headers=ceo_headers).status_code == 403

    admin_headers = _admin_headers(client)
    assert client.get("/api/users", headers=admin_headers).status_code == 200

    created = client.post(
        "/api/users",
        headers=admin_headers,
        json={
            "name": "Regional Admin",
            "email": _email("regional.admin"),
            "password": "Secret123!",
            "role": "admin",
            "region": "IN",
            "department": "People Operations",
        },
    )
    assert created.status_code == 201
    assert created.json()["role"] == "admin"


def test_hr_can_add_employee_but_not_privileged_users(client):
    hr_headers = login(client, "priya.nair@example.com")

    listed = client.get("/api/users", headers=hr_headers)
    assert listed.status_code == 200
    assert listed.json()
    assert all(row["role"] == "employee" for row in listed.json())

    created = client.post(
        "/api/users",
        headers=hr_headers,
        json={
            "name": "New Employee",
            "email": _email("hr.created"),
            "password": "Secret123!",
            "role": "employee",
            "region": "IN",
            "department": "Engineering",
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["role"] == "employee"

    denied = client.post(
        "/api/users",
        headers=hr_headers,
        json={
            "name": "New Admin",
            "email": _email("hr.admin"),
            "password": "Secret123!",
            "role": "admin",
            "region": "IN",
            "department": "Engineering",
        },
    )
    assert denied.status_code == 403
    assert client.patch("/api/users/u-1001", headers=hr_headers, json={"role": "admin"}).status_code == 403


def test_last_active_admin_is_protected(client):
    admin_headers = _admin_headers(client)
    admin_id = "u-2001"

    # Self-service privilege changes are refused outright.
    demote = client.patch(
        f"/api/users/{admin_id}", headers=admin_headers, json={"role": "employee"}
    )
    assert demote.status_code == 400
    assert "your own role" in demote.json()["detail"]

    deactivate = client.patch(
        f"/api/users/{admin_id}", headers=admin_headers, json={"is_active": False}
    )
    assert deactivate.status_code == 400
    assert "your own account" in deactivate.json()["detail"]

    # A no-op role update is allowed.
    role = client.patch(
        f"/api/users/{admin_id}", headers=admin_headers, json={"role": "admin"}
    )
    assert role.status_code == 200

    # The invariant itself: at least one active admin remains.
    from app.db import SessionLocal

    from app.api.users import _active_admin_count

    db = SessionLocal()
    try:
        assert _active_admin_count(db) >= 1
    finally:
        db.close()


def test_ceo_is_aggregate_only(client):
    ceo_headers = login(client, "rohan.mehta@example.com")

    assert client.get("/api/users", headers=ceo_headers).status_code == 403
    assert client.get("/api/documents", headers=ceo_headers).status_code == 403
    assert client.get("/api/traces", headers=ceo_headers).status_code == 403
    assert client.get("/api/escalations", headers=ceo_headers).status_code == 403
    assert client.post("/api/chat", headers=ceo_headers, json={"question": "leave policy"}).status_code == 403

    summary = client.get("/api/executive/summary", headers=ceo_headers)
    assert summary.status_code == 200
    body = summary.json()
    assert "total_questions" in body
    assert "by_status" in body
    # Aggregate only: no individual question/case payloads.
    assert "traces" not in body and "escalations" not in body


def test_hr_sees_documents_and_employee_directory(client):
    hr_headers = login(client, "priya.nair@example.com")
    docs = client.get("/api/documents", headers=hr_headers)
    assert docs.status_code == 200
    assert any(doc["is_synthetic"] for doc in docs.json())
    people = client.get("/api/users", headers=hr_headers)
    assert people.status_code == 200
    assert all(person["role"] == "employee" for person in people.json())


def test_demo_identity_header_can_be_disabled(client, monkeypatch):
    monkeypatch.setattr(settings, "allow_demo_identity_header", False)

    assert client.get("/api/auth/me", headers=EMPLOYEE).status_code == 401
    assert client.get("/api/auth/me", headers=HR).status_code == 401
    assert client.get("/api/auth/me", headers=CEO).status_code == 401


def test_cookie_session_and_csrf(client):
    response = client.post(
        "/api/auth/login",
        json={"email": "aarav.sharma@example.com", "password": "Demo@1234"},
    )
    assert response.status_code == 200
    csrf = response.json()["csrf_token"]
    assert csrf

    # Session restoration works from the HttpOnly cookie alone.
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["role"] == "employee"

    # A state change without the CSRF header is rejected.
    blocked = client.post("/api/chat", json={"question": "How much paternity leave?"})
    assert blocked.status_code == 403

    allowed = client.post(
        "/api/chat",
        headers={"X-CSRF-Token": csrf},
        json={"question": "How much paternity leave?"},
    )
    assert allowed.status_code == 200


def test_bearer_clients_do_not_need_csrf(client):
    headers = login(client, "aarav.sharma@example.com")
    body = ask(client, headers, "How many paternity leave days am I entitled to?")
    assert body["status"] == "answered_internal"


def test_login_rate_limit_returns_retry_after(client):
    for _ in range(4):
        response = client.post(
            "/api/auth/login",
            json={"email": "aarav.sharma@example.com", "password": "wrong-password"},
        )
        assert response.status_code == 401
        assert response.json()["detail"] == "Email or password is incorrect."

    locked = client.post(
        "/api/auth/login",
        json={"email": "aarav.sharma@example.com", "password": "wrong-password"},
    )
    assert locked.status_code == 429
    assert int(locked.headers["Retry-After"]) >= 1
    assert "Too many" in locked.json()["detail"]

    # The correct password is also blocked while the lockout is active.
    correct = client.post(
        "/api/auth/login",
        json={"email": "aarav.sharma@example.com", "password": "Demo@1234"},
    )
    assert correct.status_code == 429


def test_unknown_account_and_wrong_password_share_generic_error(client):
    unknown = client.post(
        "/api/auth/login",
        json={"email": _email("nobody"), "password": "whatever"},
    )
    known = client.post(
        "/api/auth/login",
        json={"email": "aarav.sharma@example.com", "password": "whatever"},
    )
    assert unknown.status_code == known.status_code == 401
    assert unknown.json()["detail"] == known.json()["detail"]


def test_admin_can_read_sanitized_audit_events(client):
    admin_headers = _admin_headers(client)
    response = client.get("/api/audit?limit=50", headers=admin_headers)
    assert response.status_code == 200
    events = response.json()
    assert events
    assert all("password" not in str(event["detail"]).lower() for event in events)
    assert any(event["event_type"] == "auth.login" for event in events)

    employee_headers = login(client, "aarav.sharma@example.com")
    assert client.get("/api/audit", headers=employee_headers).status_code == 403
    assert client.get("/api/audit", headers=HR).status_code == 403
