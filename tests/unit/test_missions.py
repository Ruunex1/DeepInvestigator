"""Tests for the deterministic M1 mission baseline."""

from fastapi.testclient import TestClient

from deepinvestigator.api.app import create_app
from deepinvestigator.llm.models import CompletionRequest, CompletionResponse
from deepinvestigator.llm.providers import ProviderError
from deepinvestigator.services.missions import MissionService
from deepinvestigator.tools.registry import EchoObjectiveTool, ToolRegistry


def test_mock_mission_completes_with_controlled_tool_result() -> None:
    """The default API completes a mission with no external provider dependency."""
    client = TestClient(create_app())

    submitted = client.post("/v1/missions", json={"objective": "Inspect the conveyor belt."})

    assert submitted.status_code == 202
    mission_id = submitted.json()["mission_id"]
    mission = client.get(f"/v1/missions/{mission_id}")
    report = client.get(f"/v1/missions/{mission_id}/report")

    assert mission.status_code == 200
    assert mission.json()["status"] == "completed"
    assert mission.json()["tool_results"] == [
        {
            "tool_name": "echo_objective",
            "status": "success",
            "output": {"objective": "Inspect the conveyor belt."},
            "error": None,
        }
    ]
    assert report.status_code == 200
    assert (
        report.json()["summary"] == "Mock investigation completed after controlled tool execution."
    )


def test_mission_objective_is_validated() -> None:
    """The API rejects a blank objective before it reaches the provider."""
    response = TestClient(create_app()).post("/v1/missions", json={"objective": ""})

    assert response.status_code == 422


def test_unknown_mission_returns_not_found() -> None:
    """Mission lookup does not expose internal storage details."""
    response = TestClient(create_app()).get("/v1/missions/00000000-0000-0000-0000-000000000000")

    assert response.status_code == 404
    assert response.json() == {"detail": "Mission not found"}


class FailingProvider:
    """Provider double that simulates an unavailable local model."""

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        raise ProviderError("Provider unavailable")


def test_provider_failure_is_recorded_on_mission() -> None:
    """A provider outage produces a typed failed mission instead of an exception leak."""
    service = MissionService(
        provider=FailingProvider(),
        tools=ToolRegistry([EchoObjectiveTool()]),
    )

    mission = service.submit("Inspect an unavailable system.")

    assert mission.status == "failed"
    assert mission.error == "Provider unavailable"
