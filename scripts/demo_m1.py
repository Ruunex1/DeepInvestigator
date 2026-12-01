"""Run the deterministic M1 API baseline without an external LLM."""

from fastapi.testclient import TestClient

from deepinvestigator.api.app import create_app


def main() -> None:
    """Submit and print one complete local mission."""
    client = TestClient(create_app())
    submitted = client.post(
        "/v1/missions",
        json={"objective": "Inspect a synthetic production-line incident."},
    )
    submitted.raise_for_status()
    mission_id = submitted.json()["mission_id"]
    report = client.get(f"/v1/missions/{mission_id}/report")
    report.raise_for_status()
    print(report.json())


if __name__ == "__main__":
    main()
