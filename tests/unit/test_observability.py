"""Offline privacy and correlation checks for structured events."""

import asyncio
import json
import logging
from datetime import datetime

import httpx
from fastapi.testclient import TestClient

from deepinvestigator.api.app import create_app
from deepinvestigator.observability import configure_logging, emit, request_id, safe_request_id


def test_http_and_mission_events_are_correlated_and_redacted(capsys) -> None:
    secret = "SYNTHETIC_SECRET_DO_NOT_LOG"
    with TestClient(create_app()) as client:
        response = client.post(
            "/v1/missions?query=" + secret,
            headers={"X-Request-ID": "safe-id"},
            json={"objective": secret},
        )
        assert response.status_code == 202
        assert response.headers["X-Request-ID"] == "safe-id"
    output = capsys.readouterr().out
    assert secret not in output
    events = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    mission = next(event for event in events if event["event"] == "mission.completed")
    http = next(event for event in events if event["event"] == "http.request.completed")
    assert mission["request_id"] == http["request_id"] == "safe-id"
    assert mission["mission_id"] == response.json()["mission_id"]
    assert http["route"] == "/v1/missions"
    assert sum(event["event"] == "http.request.completed" for event in events) == 1


def test_invalid_request_id_and_unmatched_route(capsys) -> None:
    with TestClient(create_app()) as client:
        response = client.get("/not-a-route", headers={"X-Request-ID": "invalid value"})
        assert response.status_code == 404
        assert response.headers["X-Request-ID"] != "invalid value"
    events = [
        json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")
    ]
    assert events[-1]["route"] == "<unmatched>"


def test_json_schema_utc_and_context_cleanup(capsys) -> None:
    configure_logging()
    token = request_id.set("correlation")
    try:
        emit("test.completed", duration_ms=0, ignored="SENTINEL")
    finally:
        request_id.reset(token)
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1
    event = json.loads(lines[0])
    assert datetime.fromisoformat(event["timestamp"]).utcoffset().total_seconds() == 0
    assert event["level"] == "INFO" and event["service"] == "deepinvestigator"
    assert event["request_id"] == "correlation" and event["duration_ms"] == 0
    assert "SENTINEL" not in lines[0]
    assert request_id.get() is None


def test_configure_twice_and_level(monkeypatch, capsys) -> None:
    monkeypatch.setenv("DEEPINVESTIGATOR_LOG_LEVEL", "WARNING")
    configure_logging()
    configure_logging()
    emit("hidden")
    assert capsys.readouterr().out == ""
    monkeypatch.setenv("DEEPINVESTIGATOR_LOG_LEVEL", "INFO")
    configure_logging()
    configure_logging()
    emit("once")
    assert len(capsys.readouterr().out.splitlines()) == 1
    assert len(logging.getLogger("deepinvestigator.events").handlers) == 1
    assert logging.getLogger("uvicorn.access").disabled
    assert len(logging.getLogger("uvicorn.error").filters) == 1


def test_emit_outside_lifespan_and_unsupported_fields(capsys) -> None:
    configure_logging()
    emit("outside.lifespan", duration_ms=object(), extra_secret="SECRET_SENTINEL")
    line = capsys.readouterr().out.strip()
    event = json.loads(line)
    assert event["event"] == "outside.lifespan"
    assert "duration_ms" not in event and "SECRET_SENTINEL" not in line


def test_untrusted_metadata_values_are_normalized(capsys) -> None:
    configure_logging()
    emit(
        "llm.completed",
        provider="SYNTHETIC_PROVIDER_SECRET",
        model_id="SYNTHETIC_MODEL_SECRET",
        tool_name="SYNTHETIC_TOOL_SECRET",
        stop_reason="SYNTHETIC_STOP_SECRET",
        error_type="SYNTHETIC_ERROR_SECRET",
        storage_backend="SYNTHETIC_STORAGE_SECRET",
        strategy="SYNTHETIC_STRATEGY_SECRET",
        status="SYNTHETIC_STATUS_SECRET",
        method="SYNTHETIC_METHOD_SECRET",
    )
    output = capsys.readouterr().out
    assert "SYNTHETIC_" not in output
    event = json.loads(output)
    for field in (
        "provider",
        "model_id",
        "tool_name",
        "stop_reason",
        "error_type",
        "storage_backend",
        "strategy",
        "status",
        "method",
    ):
        assert event[field] == "other"


def test_request_ids_and_validation_error(capsys) -> None:
    with TestClient(create_app()) as client:
        generated = client.get("/health")
        valid = client.get("/health", headers={"X-Request-ID": "valid_123"})
        oversized = client.get("/health", headers={"X-Request-ID": "x" * 65})
        invalid = client.post("/v1/missions", json={"objective": ""})
    assert len(generated.headers["X-Request-ID"]) == 32
    assert valid.headers["X-Request-ID"] == "valid_123"
    assert oversized.headers["X-Request-ID"] != "x" * 65
    assert invalid.status_code == 422
    events = [
        json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")
    ]
    http = [event for event in events if event["event"] == "http.request.completed"]
    assert len(http) == 4
    assert [event["status_code"] for event in http] == [200, 200, 200, 422]
    assert safe_request_id("bad id") != "bad id"
    assert "\n" not in safe_request_id("valid\nINJECTED")


def test_dynamic_route_and_privacy(capsys) -> None:
    sentinel = "PRIVATE_SENTINEL_VALUE"
    with TestClient(create_app()) as client:
        response = client.get(
            "/v1/missions/00000000-0000-0000-0000-000000000000?query=" + sentinel,
            headers={"Authorization": "Bearer " + sentinel, "Cookie": "session=" + sentinel},
        )
    assert response.status_code == 404
    output = capsys.readouterr().out
    assert sentinel not in output and "00000000-0000-0000-0000-000000000000" not in output
    event = json.loads(output.splitlines()[-1])
    assert event["route"] == "/v1/missions/{mission_id}"
    assert "client" not in event and "query" not in event


def test_unhandled_exception_has_no_fabricated_status(capsys) -> None:
    app = create_app()

    @app.get("/failure")
    async def failure():
        raise RuntimeError("SENSITIVE_EXCEPTION_SENTINEL")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/failure")
    assert response.status_code == 500
    output = capsys.readouterr().out
    assert "SENSITIVE_EXCEPTION_SENTINEL" not in output
    event = json.loads(output.splitlines()[-1])
    assert event["status_code"] is None and event["route"] == "/failure"


def test_overlapping_requests_keep_context_isolated(capsys) -> None:
    async def exercise() -> None:
        app = create_app()
        entered = 0
        gate = asyncio.Event()

        @app.get("/overlap/{item}")
        async def overlap(item: str):
            nonlocal entered
            entered += 1
            if entered == 2:
                gate.set()
            await asyncio.wait_for(gate.wait(), timeout=3)
            emit("overlap.test")
            return {"item": item}

        configure_logging()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            first, second = await asyncio.gather(
                client.get("/overlap/one", headers={"X-Request-ID": "first"}),
                client.get("/overlap/two", headers={"X-Request-ID": "second"}),
            )
        assert first.headers["X-Request-ID"] == "first"
        assert second.headers["X-Request-ID"] == "second"

    asyncio.run(exercise())
    events = [
        json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")
    ]
    http = [event for event in events if event["event"] == "http.request.completed"]
    assert {event["request_id"] for event in http} == {"first", "second"}
    assert all(event["route"] == "/overlap/{item}" for event in http)
    assert {event["request_id"] for event in events if event["event"] == "overlap.test"} == {
        "first",
        "second",
    }
