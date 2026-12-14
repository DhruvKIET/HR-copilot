from __future__ import annotations

import uuid

from app.core.config import settings

from .conftest import CEO, EMPLOYEE, HR, ask, login


def _email(prefix: str) -> str:
    return f"{prefix}.{uuid.uuid4().hex[:10]}@example.com"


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


def test_registration_forces_employee_role(client):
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


def test_user_management_is_hr_and_ceo_scoped(client):
    employee_headers = login(client, "aarav.sharma@example.com")
    assert client.get("/api/users", headers=employee_headers).status_code == 403

    hr_headers = login(client, "priya.nair@example.com")
    assert client.get("/api/users", headers=hr_headers).status_code == 200

    hr_creates_admin = client.post(
        "/api/users",
        headers=hr_headers,
        json={
            "name": "Regional Admin",
            "email": _email("regional.admin"),
            "password": "Secret123!",
            "role": "admin",
            "region": "IN",
            "department": "People Operations",
        },
    )
    assert hr_creates_admin.status_code == 201
    assert hr_creates_admin.json()["role"] == "admin"

    hr_cannot_create_ceo = client.post(
        "/api/users",
        headers=hr_headers,
        json={
            "name": "Shadow Executive",
            "email": _email("shadow.exec"),
            "password": "Secret123!",
            "role": "ceo",
            "region": "GLOBAL",
            "department": "Executive Office",
        },
    )
    assert hr_cannot_create_ceo.status_code == 403

    ceo_headers = login(client, "rohan.mehta@example.com")
    ceo_creates_ceo = client.post(
        "/api/users",
        headers=ceo_headers,
        json={
            "name": "Second Executive",
            "email": _email("second.exec"),
            "password": "Secret123!",
            "role": "ceo",
            "region": "GLOBAL",
            "department": "Executive Office",
        },
    )
    assert ceo_creates_ceo.status_code == 201
    assert ceo_creates_ceo.json()["role"] == "ceo"


def test_ceo_has_global_document_visibility(client):
    employee_headers = login(client, "aarav.sharma@example.com")
    employee_docs = client.get("/api/documents", headers=employee_headers).json()
    assert {doc["region"] for doc in employee_docs} <= {"IN", "GLOBAL"}
    assert {doc["access_role"] for doc in employee_docs} == {"employee"}

    admin_headers = login(client, "maya.iyer@example.com")
    admin_docs = client.get("/api/documents", headers=admin_headers).json()
    assert {doc["region"] for doc in admin_docs} <= {"IN", "GLOBAL"}
    assert "admin" in {doc["access_role"] for doc in admin_docs}

    ceo_headers = login(client, "rohan.mehta@example.com")
    ceo_docs = client.get("/api/documents", headers=ceo_headers).json()
    regions = {doc["region"] for doc in ceo_docs}
    assert {"IN", "US", "GLOBAL"} <= regions
    assert {"employee", "admin"} <= {doc["access_role"] for doc in ceo_docs}


def test_ceo_answers_cross_region_question(client):
    headers = login(client, "rohan.mehta@example.com")
    body = ask(client, headers, "How many annual leave days do US employees get?")
    assert body["status"] == "answered_internal"

    trace = client.get(f"/api/traces/{body['trace_id']}", headers=headers).json()
    regions = {item["region"] for item in trace["evidence"]}
    assert "US" in regions


def test_demo_identity_header_can_be_disabled(client, monkeypatch):
    monkeypatch.setattr(settings, "allow_demo_identity_header", False)

    assert client.get("/api/auth/me", headers=EMPLOYEE).status_code == 401
    assert client.get("/api/auth/me", headers=HR).status_code == 401
    assert client.get("/api/auth/me", headers=CEO).status_code == 401
