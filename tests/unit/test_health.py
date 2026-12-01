"""Tests for the public health endpoint."""

from fastapi.testclient import TestClient

from deepinvestigator.api.app import app


def test_health_check_returns_ok() -> None:
    """The service exposes a stable liveness response."""
    response = TestClient(app).get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
