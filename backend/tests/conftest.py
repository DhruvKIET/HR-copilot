from __future__ import annotations

import os
import tempfile

# Configure an isolated database *before* importing the application.
_TEST_DIR = tempfile.mkdtemp(prefix="hr_copilot_tests_")
os.environ["DATABASE_URL"] = "sqlite:///" + (_TEST_DIR + "/test.db").replace("\\", "/")
os.environ["SEED_DEMO_DATA"] = "true"
os.environ["LLM_PROVIDER"] = "demo"
os.environ["EMBEDDING_PROVIDER"] = "local"
os.environ["WEB_SEARCH_PROVIDER"] = "none"
os.environ["LOG_LEVEL"] = "WARNING"
os.environ["ALLOW_DEMO_IDENTITY_HEADER"] = "true"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import reset_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.auth import DEMO_PASSWORD, reset_all_rate_limits  # noqa: E402

EMPLOYEE = {"X-Employee-Id": "u-1001"}
ADMIN = {"X-Employee-Id": "u-2001"}
MANAGER = ADMIN
HR = {"X-Employee-Id": "u-3001"}
CEO = {"X-Employee-Id": "u-4001"}
US_EMPLOYEE = {"X-Employee-Id": "u-1002"}
SG_EMPLOYEE = {"X-Employee-Id": "u-1003"}


def login(client: TestClient, email: str, password: str = DEMO_PASSWORD) -> dict:
    response = client.post(
        "/api/auth/login",
        headers={"X-Auth-Mode": "bearer"},
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def client():
    reset_db()
    reset_all_rate_limits()
    with TestClient(app) as test_client:
        yield test_client


def ask(client: TestClient, headers: dict, question: str) -> dict:
    response = client.post("/api/chat", headers=headers, json={"question": question})
    assert response.status_code == 200, response.text
    return response.json()
