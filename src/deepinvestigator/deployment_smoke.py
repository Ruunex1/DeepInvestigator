"""Bounded in-container application smoke test; never prints evidence or inputs."""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import IO, Any
from uuid import UUID

import httpx

from deepinvestigator import observability

_EVENTS = {
    "http.request.completed",
    "http.request.error",
    "document.ingestion.completed",
    "retrieval.completed",
    "mission.completed",
    "tool.completed",
    "llm.completed",
    "citation.verification.completed",
}
_ROUTES = {
    "/health",
    "/v1/documents/storage",
    "/v1/documents/storage/{document_key:path}",
    "/v1/documents/search",
    "/v1/missions",
    "/v1/missions/{mission_id}",
    "/v1/missions/{mission_id}/report",
    "<unmatched>",
}


class SmokeFailure(RuntimeError):
    """A named acceptance criterion failed."""


def _require(condition: bool, stage: str) -> None:
    if not condition:
        raise SmokeFailure(stage)


def check_application(
    client: httpx.Client,
    *,
    expected: list[str],
    document: str,
    query: str,
    checkpoint_dir: Path,
) -> None:
    """Validate metadata only; never emit retrieved contents or user inputs."""
    health = client.get("/health")
    _require(health.status_code == 200 and health.json().get("status") == "ok", "health")
    listed = client.get("/v1/documents/storage")
    _require(listed.status_code == 200, "list")
    documents = listed.json()
    _require(isinstance(documents, list), "list")
    keys = {item.get("key") for item in documents if isinstance(item, dict)}
    _require(bool(expected) and set(expected).issubset(keys) and document in keys, "list")
    ingest = client.post(f"/v1/documents/storage/{document}")
    _require(ingest.status_code == 200, "ingest")
    ingested = ingest.json()
    _require(ingested.get("chunk_count", 0) > 0 and bool(ingested.get("id")), "ingest")
    search = client.get("/v1/documents/search", params={"query": query, "limit": 2})
    _require(search.status_code == 200, "retrieval")
    passages = search.json()
    _require(
        isinstance(passages, list)
        and bool(passages)
        and all(
            isinstance(p, dict)
            and bool(p.get("evidence_id"))
            and p.get("document_id") == ingested["id"]
            and isinstance(p.get("page_number"), int)
            and p["page_number"] > 0
            and str(p.get("source_reference", "")).startswith("s3://")
            for p in passages
        ),
        "retrieval",
    )
    accepted = client.post(
        "/v1/missions", json={"objective": "Inspect a synthetic production-line incident."}
    )
    _require(accepted.status_code == 202, "mission")
    try:
        mission_id = str(UUID(accepted.json()["mission_id"]))
    except (KeyError, TypeError, ValueError) as error:
        raise SmokeFailure("mission") from error
    mission = client.get(f"/v1/missions/{mission_id}")
    _require(mission.status_code == 200, "mission")
    state = mission.json()
    _require(state.get("status") == "completed" and state.get("provider_name") == "mock", "mission")
    report = client.get(f"/v1/missions/{mission_id}/report")
    _require(report.status_code == 200 and report.json().get("mission_id") == mission_id, "report")
    checkpoint = checkpoint_dir / f"{mission_id}.json"
    _require(checkpoint.is_file(), "checkpoint")
    saved: dict[str, Any] = json.loads(checkpoint.read_text(encoding="utf-8"))
    _require(saved.get("id") == mission_id and saved.get("status") == "completed", "checkpoint")


def _alarm(_signum: int, _frame: Any) -> None:
    raise TimeoutError("deadline")


def relay_events(stream: IO[bytes]) -> None:
    """Re-emit only approved structured events through the existing sanitizer."""
    for raw in iter(lambda: stream.readline(65536), b""):
        if not raw.endswith(b"\n"):
            continue
        try:
            data = json.loads(raw)
            if not isinstance(data, dict) or data.get("event") not in _EVENTS:
                continue
            fields = {
                key: value
                for key, value in data.items()
                if key in observability._FIELDS
                and (
                    (key in observability._CATEGORIES and isinstance(value, str))
                    or (key == "route" and value in _ROUTES)
                    or (
                        key not in observability._CATEGORIES
                        and key != "route"
                        and isinstance(value, (int, float, bool, type(None)))
                    )
                )
            }
            rid = data.get("request_id")
            mid = data.get("mission_id")
            sanitized_mission = str(UUID(mid)) if isinstance(mid, str) else None
            request_token = observability.request_id.set(
                rid if isinstance(rid, str) and re.fullmatch(r"[a-f0-9]{32}", rid) else None
            )
            mission_token = observability.mission_id.set(sanitized_mission)
            try:
                observability.emit(data["event"], **fields)
            finally:
                observability.request_id.reset(request_token)
                observability.mission_id.reset(mission_token)
        except (ValueError, TypeError, UnicodeDecodeError):
            continue


def stop_child(process: subprocess.Popen[bytes]) -> bool:
    """Bound shutdown; return false instead of leaking exception details."""
    try:
        if process.poll() is not None:
            return True
        process.terminate()
    except Exception:
        pass
    try:
        process.wait(timeout=5)
        return True
    except Exception:
        pass
    try:
        process.kill()
        process.wait(timeout=5)
        return True
    except Exception:
        return False


def main() -> int:
    """Start localhost API, enforce a hard deadline and shut it down reliably."""
    process: subprocess.Popen[bytes] | None = None
    relay: threading.Thread | None = None
    relay_failed = threading.Event()
    stage = "configuration"
    # The entrypoint runs on Linux; Windows stubs omit these POSIX attributes.
    alarm_signal = getattr(signal, "SIGALRM")  # noqa: B009
    alarm = getattr(signal, "alarm")  # noqa: B009
    old_handler = signal.signal(alarm_signal, _alarm)
    alarm(180)
    try:
        _require(os.environ.get("DEEPINVESTIGATOR_LLM_PROVIDER") == "mock", stage)
        _require(os.environ.get("DEEPINVESTIGATOR_DOCUMENT_STORAGE") == "s3", stage)
        expected = json.loads(os.environ["DEEPINVESTIGATOR_SMOKE_EXPECTED_KEYS"])
        document = os.environ["DEEPINVESTIGATOR_SMOKE_DOCUMENT"]
        query = os.environ["DEEPINVESTIGATOR_SMOKE_QUERY"]
        _require(
            isinstance(expected, list)
            and all(
                isinstance(item, str)
                and re.fullmatch(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*\.pdf", item)
                for item in expected
            )
            and document in expected
            and bool(query),
            stage,
        )
        stage = "startup"
        observability.configure_logging()
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "deepinvestigator.api.app:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8000",
                "--workers",
                "1",
                "--no-access-log",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        if process.stdout is None:
            raise SmokeFailure(stage)

        def forward() -> None:
            try:
                assert process is not None and process.stdout is not None
                relay_events(process.stdout)
            except Exception:
                relay_failed.set()

        relay = threading.Thread(target=forward, daemon=True)
        relay.start()
        with httpx.Client(base_url="http://127.0.0.1:8000", timeout=10, trust_env=False) as client:
            for _ in range(30):
                if process.poll() is not None:
                    raise SmokeFailure(stage)
                try:
                    if client.get("/health", timeout=2).status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(1)
            else:
                raise SmokeFailure(stage)
            stage = "checks"
            check_application(
                client,
                expected=expected,
                document=document,
                query=query,
                checkpoint_dir=Path("data/processed/checkpoints"),
            )
        _require(process.poll() is None, "api_process")
        result = {"event": "deployment.smoke", "status": "success"}
        code = 0
    except Exception as error:
        result = {
            "event": "deployment.smoke",
            "status": "failure",
            "stage": str(error) if isinstance(error, SmokeFailure) else stage,
        }
        code = 1
    finally:
        alarm(0)
        signal.signal(alarm_signal, old_handler)
        if process is not None and not stop_child(process):
            result = {"event": "deployment.smoke", "status": "failure", "stage": "cleanup"}
            code = 1
        if relay is not None:
            relay.join(timeout=2)
            if relay.is_alive() or relay_failed.is_set():
                result = {"event": "deployment.smoke", "status": "failure", "stage": "cleanup"}
                code = 1
    print(json.dumps(result, separators=(",", ":")), flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
