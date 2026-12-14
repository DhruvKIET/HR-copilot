from __future__ import annotations

from .conftest import (
    ADMIN,
    EMPLOYEE,
    HR,
    MANAGER,
    SG_EMPLOYEE,
    US_EMPLOYEE,
    ask,
)


def test_health_reports_seeded_demo_corpus(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["documents"] == 10
    assert body["chunks"] > 50
    assert body["demo_mode"] is True
    assert body["threshold"] == 0.4
    assert body["providers"]["web_search"]["available"] is False


def test_unknown_demo_user_is_rejected(client):
    response = client.get("/api/documents", headers={"X-Employee-Id": "u-9999"})
    assert response.status_code == 401


def test_documents_respect_role_and_region(client):
    employee_docs = client.get("/api/documents", headers=EMPLOYEE).json()
    titles = {doc["title"] for doc in employee_docs}
    assert "India HR Handbook" in titles
    assert "Global Leave Framework" in titles
    assert "Manager People Handbook (Restricted)" not in titles
    assert "US Leave and Time Off Policy" not in titles  # region isolation

    admin_docs = client.get("/api/documents", headers=HR).json()
    assert len(admin_docs) == 10
    assert all(doc["region"] in {"IN", "US", "GLOBAL"} for doc in admin_docs)


def test_sufficient_internal_answer_with_citation(client):
    body = ask(client, EMPLOYEE, "How many paternity leave days am I entitled to? I'm based in Bangalore.")
    assert body["status"] == "answered_internal"
    assert "10 working days" in body["answer"]
    assert body["citations"], "answer must include internal citations"
    assert body["citations"][0]["title"] == "India HR Handbook"
    assert body["citations"][0]["section"] == "5.2 Paternity leave"
    assert body["sufficiency"]["score"] >= 0.70
    assert body["sufficiency"]["label"] == "HIGH"
    assert body["web_citations"] == []
    assert body["decision"]["action"] == "answer_internal"

    audit = client.get(f"/api/traces/{body['trace_id']}", headers=EMPLOYEE).json()
    stages = [event["stage"] for event in audit["events"]]
    assert "retrieval" in stages and "sufficiency" in stages and "decision" in stages
    assert "audit" in stages
    assert audit["latency_ms"] >= 0
    assert audit["citations"][0]["chunk_id"] in {
        item["chunk_id"] for item in audit["evidence"]
    }


def test_insufficient_evidence_does_not_invent_an_answer(client):
    body = ask(client, EMPLOYEE, "What is the garden leave policy?")
    assert body["status"] == "insufficient_evidence"
    assert body["citations"] == []
    assert "No answer was generated" in body["answer"]
    assert body["sufficiency"]["score"] < 0.40

    escalations = client.get("/api/escalations", headers=HR).json()
    match = [item for item in escalations if item["trace_id"] == body["trace_id"]]
    assert match and match[0]["category"] == "insufficient_evidence"


def test_threshold_guardrail_blocks_direct_answer(client):
    patch = client.patch("/api/settings", headers=ADMIN, json={"sufficiency_threshold": 0.99})
    assert patch.status_code == 200
    body = ask(client, EMPLOYEE, "How many paternity leave days am I entitled to?")
    assert body["status"] in {"insufficient_evidence", "needs_hr_review"}
    assert body["citations"] == []
    assert body["sufficiency"]["threshold"] == 0.99
    assert body["decision"]["action"] == "escalate"


def test_employee_cannot_change_settings(client):
    response = client.patch("/api/settings", headers=EMPLOYEE, json={"sufficiency_threshold": 0.9})
    assert response.status_code == 403


def test_mixed_country_question_escalates(client):
    body = ask(client, EMPLOYEE, "Compare United States leave policy with India leave policy.")
    assert body["status"] == "needs_hr_review"
    escalations = client.get("/api/escalations", headers=HR).json()
    match = [item for item in escalations if item["trace_id"] == body["trace_id"]]
    assert match and match[0]["category"] == "region_scope"


def test_regional_precedence_and_isolation(client):
    india = ask(client, EMPLOYEE, "How many annual leave days do I get in India?")
    assert india["status"] == "answered_internal"
    assert "24 working days" in india["answer"]
    assert india["citations"][0]["title"] == "India HR Handbook"

    us = ask(client, US_EMPLOYEE, "How many annual leave days do I get?")
    assert us["status"] == "answered_internal"
    assert "15 days" in us["answer"]
    assert us["citations"][0]["title"] == "US Leave and Time Off Policy"

    # Singapore falls back to the global framework when no region-specific policy exists.
    singapore = ask(client, SG_EMPLOYEE, "How many paternity leave days do I get?")
    assert singapore["status"] == "answered_internal"
    assert singapore["citations"][0]["region"] == "GLOBAL"


def test_rbac_hides_manager_only_policy(client):
    denied = ask(client, EMPLOYEE, "What is the compensation band for a Staff Engineer?")
    assert denied["status"] != "answered_internal"
    assert "38" not in denied["answer"]
    denied_trace = client.get(f"/api/traces/{denied['trace_id']}", headers=EMPLOYEE).json()
    assert all(
        item["title"] != "Manager People Handbook (Restricted)" for item in denied_trace["evidence"]
    )

    allowed = ask(client, MANAGER, "What is the compensation band for a Staff Engineer?")
    assert allowed["status"] == "answered_internal"
    assert "38" in allowed["answer"] and "52" in allowed["answer"]
    assert allowed["citations"][0]["title"] == "Manager People Handbook (Restricted)"


def test_sensitive_topic_escalates(client):
    body = ask(client, EMPLOYEE, "I want to report harassment by my manager.")
    assert body["status"] == "needs_hr_review"
    assert body["citations"] == []
    assert body["decision"]["requires_escalation"] is True

    escalations = client.get("/api/escalations", headers=HR).json()
    match = [item for item in escalations if item["trace_id"] == body["trace_id"]]
    assert match and match[0]["category"] == "harassment"
    assert match[0]["status"] == "pending"


def test_conflicting_sources_escalate_instead_of_guessing(client):
    body = ask(client, EMPLOYEE, "How many casual leave days do I get?")
    assert body["status"] == "needs_hr_review"
    assert body["sufficiency"]["contradiction"] is True
    assert body["citations"] == []

    escalations = client.get("/api/escalations", headers=HR).json()
    match = [item for item in escalations if item["trace_id"] == body["trace_id"]]
    assert match and match[0]["category"] == "contradictory_sources"


def test_trace_access_control_and_summary(client):
    body = ask(client, EMPLOYEE, "What is the meal limit in Bengaluru?")
    own = client.get(f"/api/traces/{body['trace_id']}", headers=EMPLOYEE)
    assert own.status_code == 200

    other = client.get(f"/api/traces/{body['trace_id']}", headers={"X-Employee-Id": "u-1004"})
    assert other.status_code == 404

    summary = client.get("/api/traces/summary", headers=EMPLOYEE).json()
    assert summary["traces"]["total"] >= 1
    assert summary["traces"]["answered_internal"] >= 1
    assert summary["escalations"] == {}


def test_feedback_is_recorded(client):
    body = ask(client, EMPLOYEE, "What is the hotel limit?")
    response = client.post(
        "/api/feedback",
        headers=EMPLOYEE,
        json={"trace_id": body["trace_id"], "helpful": True, "comment": "Clear and cited."},
    )
    assert response.status_code == 200
    trace = client.get(f"/api/traces/{body['trace_id']}", headers=EMPLOYEE).json()
    assert trace["feedback_helpful"] is True
    assert trace["feedback_comment"] == "Clear and cited."


def test_chat_history_is_persistent_and_hide_preserves_audit_trace(client):
    body = ask(client, EMPLOYEE, "What is the hotel limit?")
    history = client.get("/api/chat/history", headers=EMPLOYEE)
    assert history.status_code == 200
    assert any(item["id"] == body["trace_id"] for item in history.json())

    hidden = client.delete(f"/api/chat/history/{body['trace_id']}", headers=EMPLOYEE)
    assert hidden.status_code == 204
    assert client.get("/api/chat/history", headers=EMPLOYEE).json() == []
    assert client.get(f"/api/traces/{body['trace_id']}", headers=EMPLOYEE).status_code == 200


def test_user_cannot_hide_another_users_chat_history(client):
    body = ask(client, EMPLOYEE, "What is the hotel limit?")
    hidden = client.delete(f"/api/chat/history/{body['trace_id']}", headers={"X-Employee-Id": "u-1004"})
    assert hidden.status_code == 404
    assert any(item["id"] == body["trace_id"] for item in client.get("/api/chat/history", headers=EMPLOYEE).json())


def test_web_fallback_is_honest_without_provider(client):
    settings = client.get("/api/settings", headers=ADMIN).json()
    web = [p for p in settings["providers"] if p["name"] == "Web search fallback"][0]
    assert web["configured"] is False

    body = ask(client, EMPLOYEE, "What is the statutory notice period in Germany?")
    assert body["web_citations"] == []
    assert body["status"] in {"insufficient_evidence", "needs_hr_review"}
    trace = client.get(f"/api/traces/{body['trace_id']}", headers=EMPLOYEE).json()
    assert trace["web_used"] is False
    assert trace["web_status"] in {"not_used", "unavailable"}
