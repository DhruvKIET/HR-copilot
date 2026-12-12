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

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import reset_db  # noqa: E402
from app.main import app  # noqa: E402

EMPLOYEE = {"X-Employee-Id": "u-1001"}
MANAGER = {"X-Employee-Id": "u-2001"}
HR = {"X-Employee-Id": "u-3001"}
US_EMPLOYEE = {"X-Employee-Id": "u-1002"}
SG_EMPLOYEE = {"X-Employee-Id": "u-1003"}


@pytest.fixture()
def client():
    reset_db()
    with TestClient(app) as test_client:
        yield test_client


def ask(client: TestClient, headers: dict, question: str) -> dict:
    response = client.post("/api/chat", headers=headers, json={"question": question})
    assert response.status_code == 200, response.text
    return response.json()
