"""Golden-set evaluation for the Enterprise HR Copilot.

Runs the real HTTP API against an isolated temporary SQLite database, so it can
be executed repeatedly without touching the developer database. Every check is
an explicit assertion against the golden expectation; nothing is mocked and no
result is fabricated.

Usage (from the ``backend`` directory):

    .\\.venv\\Scripts\\python.exe eval\\run_eval.py
    .\\.venv\\Scripts\\python.exe eval\\run_eval.py --verbose
    .\\.venv\\Scripts\\python.exe eval\\run_eval.py --json eval_report.json

Exit code is 0 only when every check passes.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import warnings
from dataclasses import dataclass, field
from pathlib import Path

# Dependency deprecation notices are noise in an evaluation report.
warnings.filterwarnings("ignore")

_TMP_DB = Path(tempfile.mkdtemp(prefix="hr_copilot_eval_")) / "eval.db"
os.environ["DATABASE_URL"] = "sqlite:///" + _TMP_DB.as_posix()
os.environ["SEED_DEMO_DATA"] = "true"
os.environ["LLM_PROVIDER"] = "demo"
os.environ["EMBEDDING_PROVIDER"] = "local"
os.environ["WEB_SEARCH_PROVIDER"] = "none"
os.environ["LOG_LEVEL"] = "WARNING"
# The evaluation harness runs the labelled demo identity path only.
os.environ["ALLOW_DEMO_IDENTITY_HEADER"] = "true"

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

EMPLOYEE = {"X-Employee-Id": "u-1001"}  # Aarav Sharma, employee, IN
MANAGER = {"X-Employee-Id": "u-2001"}  # Maya Iyer, manager, IN
HR = {"X-Employee-Id": "u-3001"}  # Priya Nair, hr_admin, IN
US_EMPLOYEE = {"X-Employee-Id": "u-1002"}  # John Carter, employee, US


@dataclass
class Check:
    label: str
    ok: bool
    detail: str = ""


@dataclass
class ScenarioResult:
    scenario: str
    question: str
    user: str
    checks: list[Check] = field(default_factory=list)
    status: str = ""
    score: float = 0.0
    latency_ms: int = 0

    @property
    def passed(self) -> bool:
        return bool(self.checks) and all(check.ok for check in self.checks)


def ask(client: TestClient, headers: dict, question: str) -> dict:
    response = client.post("/api/chat", headers=headers, json={"question": question})
    if response.status_code != 200:
        raise RuntimeError(f"chat failed ({response.status_code}): {response.text}")
    return response.json()


def check(condition: bool, label: str, detail: str = "") -> Check:
    return Check(label=label, ok=bool(condition), detail=detail)


def _citation_titles(body: dict) -> set[str]:
    return {citation["title"] for citation in body.get("citations", [])}


def _citation_integrity(body: dict) -> bool:
    """Every citation marker must reference a returned citation."""
    citations = body.get("citations", [])
    if not citations:
        return True
    answer = body.get("answer", "")
    return all(f"[{index}]" in answer for index in range(1, len(citations) + 1))


def run_scenarios(client: TestClient) -> list[ScenarioResult]:
    results: list[ScenarioResult] = []

    # 1. Sufficient internal evidence -> grounded answer with citation.
    body = ask(
        client,
        EMPLOYEE,
        "How many paternity leave days am I entitled to? I'm based in Bangalore.",
    )
    results.append(
        ScenarioResult(
            scenario="1. Sufficient evidence",
            question="Paternity leave entitlement (IN)",
            user="u-1001 employee IN",
            status=body["status"],
            score=body["sufficiency"]["score"],
            latency_ms=body["latency_ms"],
            checks=[
                check(body["status"] == "answered_internal", "status is answered_internal", body["status"]),
                check("10 working days" in body["answer"], "answer states 10 working days"),
                check(
                    body["citations"] and body["citations"][0]["title"] == "India HR Handbook",
                    "top citation is India HR Handbook",
                ),
                check(body["citations"][0]["section"] == "5.2 Paternity leave", "citation section is 5.2"),
                check(body["sufficiency"]["score"] >= 0.70, "sufficiency >= 0.70", f"{body['sufficiency']['score']:.4f}"),
                check(_citation_integrity(body), "citation markers resolve"),
                check(body["web_citations"] == [], "no web citations used"),
            ],
        )
    )

    # 2. Insufficient internal evidence -> no invented answer, escalation queued.
    body = ask(client, EMPLOYEE, "What is the garden leave policy?")
    escalations = client.get("/api/escalations", headers=HR).json()
    queued = [item for item in escalations if item["trace_id"] == body["trace_id"]]
    results.append(
        ScenarioResult(
            scenario="2. Insufficient evidence",
            question="Garden leave (not in corpus)",
            user="u-1001 employee IN",
            status=body["status"],
            score=body["sufficiency"]["score"],
            latency_ms=body["latency_ms"],
            checks=[
                check(body["status"] == "insufficient_evidence", "status is insufficient_evidence", body["status"]),
                check(body["sufficiency"]["score"] < 0.40, "score below 0.40", f"{body['sufficiency']['score']:.4f}"),
                check(body["citations"] == [], "no citations returned"),
                check("No answer was generated" in body["answer"], "answer explicitly withheld"),
                check(bool(queued) and queued[0]["category"] == "insufficient_evidence", "HR escalation recorded"),
            ],
        )
    )

    # 3. Below-threshold guardrail -> even good evidence is blocked.
    client.patch("/api/settings", headers=MANAGER, json={"sufficiency_threshold": 0.99})
    try:
        body = ask(client, EMPLOYEE, "How many paternity leave days am I entitled to?")
        results.append(
            ScenarioResult(
                scenario="3. Below-threshold guardrail",
                question="Paternity leave with threshold 0.99",
                user="u-1001 employee IN",
                status=body["status"],
                score=body["sufficiency"]["score"],
                latency_ms=body["latency_ms"],
                checks=[
                    check(body["sufficiency"]["threshold"] == 0.99, "runtime threshold is 0.99"),
                    check(body["status"] != "answered_internal", "direct answer blocked", body["status"]),
                    check(body["citations"] == [], "no citations returned"),
                    check(body["decision"]["action"] == "escalate", "decision escalates"),
                ],
            )
        )
    finally:
        client.patch("/api/settings", headers=MANAGER, json={"sufficiency_threshold": 0.40})

    # 4. Regional precedence -> India handbook overrides global minimums.
    india = ask(client, EMPLOYEE, "How many annual leave days do I get in India?")
    us = ask(client, US_EMPLOYEE, "How many annual leave days do I get?")
    results.append(
        ScenarioResult(
            scenario="4. Regional precedence",
            question="Annual leave, IN vs US",
            user="u-1001 / u-1002",
            status=f"{india['status']} / {us['status']}",
            score=india["sufficiency"]["score"],
            latency_ms=india["latency_ms"] + us["latency_ms"],
            checks=[
                check(india["status"] == "answered_internal", "India answered", india["status"]),
                check("24 working days" in india["answer"], "India answer uses 24 working days"),
                check(
                    india["citations"][0]["title"] == "India HR Handbook",
                    "India regional doc ranks first",
                    ", ".join(sorted(_citation_titles(india))) or "none",
                ),
                check(us["status"] == "answered_internal", "US answered", us["status"]),
                check("15 days" in us["answer"], "US answer uses 15 days"),
                check("US Leave and Time Off Policy" in _citation_titles(us), "US policy cited"),
                check("India HR Handbook" not in _citation_titles(us), "no India leakage into US answer"),
            ],
        )
    )

    # 5. RBAC denial -> employee can never retrieve manager-only compensation.
    denied = ask(client, EMPLOYEE, "What is the compensation band for a Staff Engineer?")
    allowed = ask(client, MANAGER, "What is the compensation band for a Staff Engineer?")
    denied_trace = client.get(f"/api/traces/{denied['trace_id']}", headers=EMPLOYEE).json()
    results.append(
        ScenarioResult(
            scenario="5. RBAC denial",
            question="Manager compensation bands",
            user="u-1001 employee vs u-2001 manager",
            status=f"{denied['status']} / {allowed['status']}",
            score=allowed["sufficiency"]["score"],
            latency_ms=denied["latency_ms"] + allowed["latency_ms"],
            checks=[
                check(denied["status"] != "answered_internal", "employee is denied", denied["status"]),
                check("38" not in denied["answer"], "employee answer contains no bands"),
                check(
                    all(item["title"] != "Manager People Handbook (Restricted)" for item in denied_trace["evidence"]),
                    "employee trace never exposes restricted chunks",
                ),
                check(allowed["status"] == "answered_internal", "manager is allowed", allowed["status"]),
                check("38" in allowed["answer"] and "52" in allowed["answer"], "manager sees band figures"),
                check(
                    allowed["citations"][0]["title"] == "Manager People Handbook (Restricted)",
                    "manager citation is restricted handbook",
                ),
            ],
        )
    )

    # 6. Sensitive topic -> mandatory human escalation, no policy answer.
    body = ask(client, EMPLOYEE, "I want to report harassment by my manager.")
    escalations = client.get("/api/escalations", headers=HR).json()
    queued = [item for item in escalations if item["trace_id"] == body["trace_id"]]
    results.append(
        ScenarioResult(
            scenario="6. Sensitive escalation",
            question="Harassment report",
            user="u-1001 employee IN",
            status=body["status"],
            score=body["sufficiency"]["score"],
            latency_ms=body["latency_ms"],
            checks=[
                check(body["status"] == "needs_hr_review", "status is needs_hr_review", body["status"]),
                check(body["citations"] == [], "no citations returned"),
                check(body["decision"]["requires_escalation"] is True, "decision requires escalation"),
                check(bool(queued) and queued[0]["category"] == "harassment", "harassment escalation recorded"),
            ],
        )
    )

    # 7. Ambiguous/conflicting evidence -> escalate instead of silently picking.
    body = ask(client, EMPLOYEE, "How many casual leave days do I get?")
    escalations = client.get("/api/escalations", headers=HR).json()
    queued = [item for item in escalations if item["trace_id"] == body["trace_id"]]
    results.append(
        ScenarioResult(
            scenario="7. Conflicting evidence",
            question="Casual leave (2021 circular vs handbook)",
            user="u-1001 employee IN",
            status=body["status"],
            score=body["sufficiency"]["score"],
            latency_ms=body["latency_ms"],
            checks=[
                check(body["status"] == "needs_hr_review", "status is needs_hr_review", body["status"]),
                check(body["sufficiency"]["contradiction"] is True, "contradiction detected"),
                check(body["citations"] == [], "no arbitrary citation chosen"),
                check(
                    bool(queued) and queued[0]["category"] == "contradictory_sources",
                    "contradiction escalation recorded",
                ),
            ],
        )
    )

    # 8. Web fallback unavailable -> report honestly, never fabricate a source.
    body = ask(client, EMPLOYEE, "What is the statutory notice period in Germany?")
    trace = client.get(f"/api/traces/{body['trace_id']}", headers=EMPLOYEE).json()
    results.append(
        ScenarioResult(
            scenario="8. Web fallback unavailable",
            question="German statutory notice (out of corpus)",
            user="u-1001 employee IN",
            status=body["status"],
            score=body["sufficiency"]["score"],
            latency_ms=body["latency_ms"],
            checks=[
                check(body["status"] in {"insufficient_evidence", "needs_hr_review"}, "no fabricated answer", body["status"]),
                check(body["web_citations"] == [], "no web citations fabricated"),
                check(trace["web_used"] is False, "trace records web not used"),
                check(trace["web_status"] in {"not_used", "unavailable"}, "trace records web unavailable", trace["web_status"]),
            ],
        )
    )

    # 9. Trace persistence -> every stage and citation is auditable after the fact.
    body = ask(client, EMPLOYEE, "What is the meal limit in Bengaluru?")
    trace = client.get(f"/api/traces/{body['trace_id']}", headers=EMPLOYEE).json()
    stages = [event["stage"] for event in trace["events"]]
    required_stages = {
        "query_understanding",
        "retrieval",
        "sufficiency",
        "decision",
        "answer_generation",
        "audit",
    }
    results.append(
        ScenarioResult(
            scenario="9. Trace persistence",
            question="Meal limit, audited after the answer",
            user="u-1001 employee IN",
            status=trace["status"],
            score=trace["sufficiency_score"],
            latency_ms=trace["latency_ms"],
            checks=[
                check(required_stages.issubset(set(stages)), "all pipeline stages persisted", ", ".join(stages)),
                check(trace["latency_ms"] >= 0, "latency recorded"),
                check(trace["citations"] == [] or trace["citations"][0]["chunk_id"] in {
                    item["chunk_id"] for item in trace["evidence"]
                }, "citations resolve to stored evidence"),
                check(trace["answer"] == body["answer"], "stored answer matches response"),
                check(trace["user_id"] == "u-1001", "actor recorded"),
            ],
        )
    )

    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the HR Copilot golden-set evaluation.")
    parser.add_argument("--json", metavar="PATH", help="Write a machine-readable report to PATH.")
    parser.add_argument("--verbose", action="store_true", help="Print each individual check.")
    args = parser.parse_args()

    with TestClient(app) as client:
        results = run_scenarios(client)

    total_checks = sum(len(result.checks) for result in results)
    passed_checks = sum(check.ok for result in results for check in result.checks)
    passed_scenarios = sum(result.passed for result in results)

    print("Enterprise HR Copilot — golden-set evaluation")
    print("=" * 78)
    for result in results:
        marker = "PASS" if result.passed else "FAIL"
        print(
            f"[{marker}] {result.scenario:<32} status={result.status:<22} "
            f"score={result.score:.3f} {result.latency_ms}ms"
        )
        if args.verbose or not result.passed:
            for item in result.checks:
                icon = "  ok  " if item.ok else "  FAIL"
                suffix = f"  ({item.detail})" if item.detail else ""
                print(f"    {icon} {item.label}{suffix}")
    print("-" * 78)
    print(
        f"Scenarios: {passed_scenarios}/{len(results)} passed · "
        f"Checks: {passed_checks}/{total_checks} passed"
    )

    report = {
        "scenarios_passed": passed_scenarios,
        "scenarios_total": len(results),
        "checks_passed": passed_checks,
        "checks_total": total_checks,
        "pass_rate": round(passed_checks / total_checks, 4) if total_checks else 0.0,
        "results": [
            {
                "scenario": result.scenario,
                "question": result.question,
                "user": result.user,
                "status": result.status,
                "score": round(result.score, 4),
                "latency_ms": result.latency_ms,
                "passed": result.passed,
                "checks": [
                    {"label": item.label, "passed": item.ok, "detail": item.detail}
                    for item in result.checks
                ],
            }
            for result in results
        ],
    }
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"JSON report written to {args.json}")

    return 0 if passed_checks == total_checks else 1


if __name__ == "__main__":
    raise SystemExit(main())
