"""Offline tests for deployment smoke acceptance and process cleanup."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest

from deepinvestigator import deployment_smoke as smoke


def _client(
    mission_id: str,
    *,
    missing_evidence: bool = False,
    mission_status: str = "completed",
    provider: str = "mock",
    fail_health: bool = False,
) -> httpx.Client:
    def handle(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/health":
            if fail_health:
                return httpx.Response(503, json={"detail": "SYNTHETIC_SECRET"})
            payload: Any = {"status": "ok"}
        elif path == "/v1/documents/storage":
            payload = [{"key": "manual.pdf"}]
        elif path == "/v1/documents/storage/manual.pdf":
            payload = {"id": "document", "chunk_count": 1}
        elif path == "/v1/documents/search":
            payload = (
                []
                if missing_evidence
                else [
                    {
                        "document_id": "document",
                        "evidence_id": "e1",
                        "page_number": 1,
                        "source_reference": "s3://fictional/manual.pdf",
                    }
                ]
            )
        elif path == "/v1/missions":
            return httpx.Response(202, json={"mission_id": mission_id})
        elif path.endswith("/report"):
            payload = {"mission_id": mission_id}
        else:
            payload = {"status": mission_status, "provider_name": provider}
        return httpx.Response(200, json=payload)

    return httpx.Client(base_url="http://127.0.0.1:8000", transport=httpx.MockTransport(handle))


def test_accepts_valid_metadata_and_checkpoint(tmp_path: Path) -> None:
    mission_id = str(uuid4())
    (tmp_path / f"{mission_id}.json").write_text(
        json.dumps({"id": mission_id, "status": "completed"}), encoding="utf-8"
    )
    with _client(mission_id) as client:
        smoke.check_application(
            client,
            expected=["manual.pdf"],
            document="manual.pdf",
            query="test",
            checkpoint_dir=tmp_path,
        )


def test_rejects_missing_retrieval_evidence(tmp_path: Path) -> None:
    with (
        _client(str(uuid4()), missing_evidence=True) as client,
        pytest.raises(smoke.SmokeFailure, match="retrieval"),
    ):
        smoke.check_application(
            client,
            expected=["manual.pdf"],
            document="manual.pdf",
            query="test",
            checkpoint_dir=tmp_path,
        )


def test_main_stops_child_on_deadline(monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    class Process:
        stopped = False
        stdout = io.BytesIO()

        def poll(self) -> None:
            return None

        def terminate(self) -> None:
            self.stopped = True

        def wait(self, timeout: int) -> int:
            return 0

    process = Process()
    monkeypatch.setattr(smoke.signal, "SIGALRM", 14, raising=False)
    monkeypatch.setattr(smoke.signal, "signal", lambda *_: None)
    monkeypatch.setattr(smoke.signal, "alarm", lambda *_: None, raising=False)
    monkeypatch.setattr(subprocess, "Popen", lambda *_, **__: process)
    monkeypatch.setenv("DEEPINVESTIGATOR_LLM_PROVIDER", "mock")
    monkeypatch.setenv("DEEPINVESTIGATOR_DOCUMENT_STORAGE", "s3")
    monkeypatch.setenv("DEEPINVESTIGATOR_SMOKE_EXPECTED_KEYS", '["manual.pdf"]')
    monkeypatch.setenv("DEEPINVESTIGATOR_SMOKE_DOCUMENT", "manual.pdf")
    monkeypatch.setenv("DEEPINVESTIGATOR_SMOKE_QUERY", "synthetic")
    monkeypatch.setattr(
        smoke.httpx.Client, "get", lambda *_, **__: (_ for _ in ()).throw(TimeoutError())
    )
    assert smoke.main() == 1
    assert process.stopped
    assert json.loads(capsys.readouterr().out)["status"] == "failure"


def test_main_kills_unresponsive_child_and_reports_success(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    class Process:
        killed = False
        waits = 0
        stdout = io.BytesIO()

        def poll(self) -> None:
            return None

        def terminate(self) -> None:
            pass

        def kill(self) -> None:
            self.killed = True

        def wait(self, timeout: int) -> int:
            self.waits += 1
            if self.waits == 1:
                raise subprocess.TimeoutExpired("synthetic", timeout)
            return 0

    process = Process()
    monkeypatch.setattr(smoke.signal, "SIGALRM", 14, raising=False)
    monkeypatch.setattr(smoke.signal, "signal", lambda *_: None)
    monkeypatch.setattr(smoke.signal, "alarm", lambda *_: None, raising=False)
    monkeypatch.setattr(subprocess, "Popen", lambda *_, **__: process)
    monkeypatch.setenv("DEEPINVESTIGATOR_LLM_PROVIDER", "mock")
    monkeypatch.setenv("DEEPINVESTIGATOR_DOCUMENT_STORAGE", "s3")
    monkeypatch.setenv("DEEPINVESTIGATOR_SMOKE_EXPECTED_KEYS", '["manual.pdf"]')
    monkeypatch.setenv("DEEPINVESTIGATOR_SMOKE_DOCUMENT", "manual.pdf")
    monkeypatch.setenv("DEEPINVESTIGATOR_SMOKE_QUERY", "synthetic")
    monkeypatch.setattr(smoke.httpx.Client, "get", lambda *_, **__: httpx.Response(200))
    monkeypatch.setattr(smoke, "check_application", lambda *_, **__: None)
    assert smoke.main() == 0
    assert process.killed and process.waits == 2
    assert json.loads(capsys.readouterr().out)["status"] == "success"


@pytest.mark.parametrize(("status", "provider"), [("failed", "mock"), ("completed", "bedrock")])
def test_rejects_failed_mission_or_non_mock_provider(
    tmp_path: Path, status: str, provider: str
) -> None:
    with (
        _client(str(uuid4()), mission_status=status, provider=provider) as client,
        pytest.raises(smoke.SmokeFailure, match="mission"),
    ):
        smoke.check_application(
            client,
            expected=["manual.pdf"],
            document="manual.pdf",
            query="test",
            checkpoint_dir=tmp_path,
        )


@pytest.mark.parametrize("checkpoint", ["missing", "invalid"])
def test_rejects_missing_or_invalid_checkpoint(tmp_path: Path, checkpoint: str) -> None:
    mission_id = str(uuid4())
    if checkpoint == "invalid":
        (tmp_path / f"{mission_id}.json").write_text(
            json.dumps({"id": mission_id, "status": "failed"}), encoding="utf-8"
        )
    with _client(mission_id) as client, pytest.raises(smoke.SmokeFailure, match="checkpoint"):
        smoke.check_application(
            client,
            expected=["manual.pdf"],
            document="manual.pdf",
            query="test",
            checkpoint_dir=tmp_path,
        )


def test_rejects_invalid_http_response_without_exposing_body(tmp_path: Path) -> None:
    with (
        _client(str(uuid4()), fail_health=True) as client,
        pytest.raises(smoke.SmokeFailure, match="health") as failure,
    ):
        smoke.check_application(
            client,
            expected=["manual.pdf"],
            document="manual.pdf",
            query="test",
            checkpoint_dir=tmp_path,
        )
    assert "SYNTHETIC_SECRET" not in str(failure.value)


def test_cleanup_failure_cannot_report_success(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    class Process:
        stdout = io.BytesIO()

        def poll(self) -> None:
            return None

        def terminate(self) -> None:
            raise OSError("SYNTHETIC_PRIVATE_ERROR")

        def kill(self) -> None:
            raise OSError("SYNTHETIC_PRIVATE_ERROR")

    monkeypatch.setattr(smoke.signal, "SIGALRM", 14, raising=False)
    monkeypatch.setattr(smoke.signal, "signal", lambda *_: None)
    monkeypatch.setattr(smoke.signal, "alarm", lambda *_: None, raising=False)
    monkeypatch.setattr(subprocess, "Popen", lambda *_, **__: Process())
    monkeypatch.setenv("DEEPINVESTIGATOR_LLM_PROVIDER", "mock")
    monkeypatch.setenv("DEEPINVESTIGATOR_DOCUMENT_STORAGE", "s3")
    monkeypatch.setenv("DEEPINVESTIGATOR_SMOKE_EXPECTED_KEYS", '["manual.pdf"]')
    monkeypatch.setenv("DEEPINVESTIGATOR_SMOKE_DOCUMENT", "manual.pdf")
    monkeypatch.setenv("DEEPINVESTIGATOR_SMOKE_QUERY", "synthetic")
    monkeypatch.setattr(smoke.httpx.Client, "get", lambda *_, **__: httpx.Response(200))
    monkeypatch.setattr(smoke, "check_application", lambda *_, **__: None)
    assert smoke.main() == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {
        "event": "deployment.smoke",
        "status": "failure",
        "stage": "cleanup",
    }
    assert "SYNTHETIC_PRIVATE_ERROR" not in captured.out + captured.err


def test_relay_preserves_safe_events_without_untrusted_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(
        smoke.observability, "emit", lambda event, **fields: events.append((event, fields))
    )
    records = [
        {
            "event": "mission.completed",
            "status": "completed",
            "persistence_status": "success",
            "objective": "SYNTHETIC_SECRET",
            "duration_ms": 3,
        },
        {"event": "deployment.smoke", "status": "success"},
        {"event": "http.request.completed", "route": "/SYNTHETIC_SECRET"},
    ]
    stream = io.BytesIO(("\n".join(json.dumps(item) for item in records) + "\n").encode())
    smoke.relay_events(stream)
    assert events == [
        (
            "mission.completed",
            {"status": "completed", "persistence_status": "success", "duration_ms": 3},
        ),
        ("http.request.completed", {}),
    ]


@pytest.mark.skipif(sys.platform != "linux", reason="SIGALRM is available on Linux")
def test_posix_alarm_interrupts_blocking_work() -> None:
    code = (
        "import signal,time; from deepinvestigator.deployment_smoke import _alarm; "
        "signal.signal(signal.SIGALRM, _alarm); signal.alarm(1); time.sleep(10)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, timeout=5, check=False
    )
    assert result.returncode != 0
    assert b"TimeoutError" in result.stderr
