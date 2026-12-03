from __future__ import annotations

import json
import os
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

import backend.api.main as api_main
from backend.core import logging as skeaberg_logging
from backend.core.config import settings
from backend.data.providers.synthetic import SyntheticProvider
from backend.data.storage import BarStore
from backend.services.market import MarketService


@contextmanager
def runtime_settings(**values):
    old = {key: os.environ.get(key) for key in values}
    try:
        for key, value in values.items():
            os.environ[key] = str(value)
        settings.cache_clear()
        yield
    finally:
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        settings.cache_clear()


@pytest.fixture()
def client(tmp_path):
    api_main._service = MarketService(
        provider=SyntheticProvider(), store=BarStore(tmp_path)
    )
    with api_main._rate_lock:
        api_main._rate_buckets.clear()
    return TestClient(api_main.app)


def test_api_key_protects_everything_except_health(client):
    with runtime_settings(SKEABERG_API_KEY="secret", SKEABERG_RATE_LIMIT_PER_MINUTE=0):
        assert client.get("/api/v1/health").status_code == 200

        denied = client.get("/api/v1/tools")
        assert denied.status_code == 401
        assert denied.json()["error"] == "unauthorized"

        assert client.get("/api/v1/tools", headers={"X-API-Key": "secret"}).status_code == 200
        assert (
            client.get(
                "/api/v1/tools", headers={"Authorization": "Bearer secret"}
            ).status_code
            == 200
        )
        assert client.get("/api/v1/tools", headers={"X-API-Key": "wrong"}).status_code == 401


def test_rate_limit_returns_429_and_retry_after(client):
    with runtime_settings(SKEABERG_RATE_LIMIT_PER_MINUTE=2, SKEABERG_API_KEY=""):
        with api_main._rate_lock:
            api_main._rate_buckets.clear()
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/health").status_code == 200
        limited = client.get("/api/v1/health")
        assert limited.status_code == 429
        assert limited.headers["Retry-After"]
        assert limited.json()["error"] == "rate_limited"


def test_structured_audit_log_has_request_id(client, tmp_path):
    log_file = tmp_path / "audit.jsonl"
    with runtime_settings(
        SKEABERG_LOG_FILE=str(log_file),
        SKEABERG_LOG_JSON="true",
        SKEABERG_LOG_LEVEL="INFO",
        SKEABERG_RATE_LIMIT_PER_MINUTE=0,
        SKEABERG_API_KEY="",
    ):
        skeaberg_logging.reset_logging()
        skeaberg_logging.configure_logging()
        response = client.get(
            "/api/v1/health", headers={"X-Request-ID": "req-test-1"}
        )
        assert response.status_code == 200
        assert response.headers["X-Request-ID"] == "req-test-1"

        lines = [json.loads(line) for line in log_file.read_text().splitlines() if line]
        matching = [line for line in lines if line.get("request_id") == "req-test-1"]
        assert matching
        assert matching[-1]["path"] == "/api/v1/health"
        assert matching[-1]["status"] == 200
        assert "client" in matching[-1]

    skeaberg_logging.reset_logging()


def test_memo_pdf_endpoint(client):
    response = client.get("/api/v1/research/memo/RELIANCE/pdf")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
    assert len(response.content) > 1000
