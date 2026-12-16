"""Loopback smoke test for the production application and JSON events."""

import json
import os
import signal
import socket
import subprocess
import sys
import time
from collections import Counter
from io import BytesIO
from pathlib import Path

import httpx
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def test_production_app_observability_smoke(tmp_path: Path) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=200)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 10 100 Td (SYNTHETIC_CONTENT_SENTINEL temperaturelimit) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    pdf = BytesIO()
    writer.write(pdf)
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "SYNTHETIC_FILENAME_SENTINEL.pdf").write_bytes(pdf.getvalue())
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("AWS_") and not k.startswith("DEEPINVESTIGATOR_")
    }
    env.update(
        {
            "DEEPINVESTIGATOR_LLM_PROVIDER": "mock",
            "DEEPINVESTIGATOR_DOCUMENT_STORAGE": "local",
            "DEEPINVESTIGATOR_LOCAL_DOCUMENT_DIRECTORY": str(corpus),
            "PYTHONPATH": str(Path.cwd() / "src"),
        }
    )
    stdout_path, stderr_path = tmp_path / "stdout.log", tmp_path / "stderr.log"
    with (
        stdout_path.open("w", encoding="utf-8") as out,
        stderr_path.open("w", encoding="utf-8") as err,
    ):
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "deepinvestigator.api.app:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--workers",
                "1",
            ],
            cwd=tmp_path,
            env=env,
            stdout=out,
            stderr=err,
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=3, trust_env=False
            ) as client:
                for _ in range(100):
                    try:
                        health = client.get("/health", headers={"X-Request-ID": "smoke-health"})
                        break
                    except httpx.TransportError:
                        time.sleep(0.1)
                else:
                    raise AssertionError("server did not start")
                assert health.status_code == 200 and health.json() == {"status": "ok"}
                ingest = client.post(
                    "/v1/documents/storage/SYNTHETIC_FILENAME_SENTINEL.pdf",
                    headers={"X-Request-ID": "smoke-ingest"},
                )
                assert ingest.status_code == 200 and ingest.json()["chunk_count"] == 1
                search = client.get(
                    "/v1/documents/search",
                    params={"query": "temperaturelimit", "limit": 2},
                    headers={"X-Request-ID": "smoke-search"},
                )
                assert search.status_code == 200 and len(search.json()) == 1
                assert search.json()[0]["document_id"] == ingest.json()["id"]
                created = client.post(
                    "/v1/missions",
                    json={"objective": "SYNTHETIC_OBJECTIVE_SENTINEL"},
                    headers={"X-Request-ID": "smoke-mission"},
                )
                assert created.status_code == 202
                mid = created.json()["mission_id"]
                mission = client.get(f"/v1/missions/{mid}", headers={"X-Request-ID": "smoke-get"})
                report = client.get(
                    f"/v1/missions/{mid}/report", headers={"X-Request-ID": "smoke-report"}
                )
                assert mission.status_code == report.status_code == 200
                assert mission.json()["status"] == "completed" and report.json()["evidence"] == []
                assert [
                    r.headers["X-Request-ID"]
                    for r in (health, ingest, search, created, mission, report)
                ] == [
                    "smoke-health",
                    "smoke-ingest",
                    "smoke-search",
                    "smoke-mission",
                    "smoke-get",
                    "smoke-report",
                ]
        finally:
            if os.name == "nt":
                process.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                process.send_signal(signal.SIGTERM)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
                raise AssertionError("server did not stop gracefully") from None
    stdout = stdout_path.read_text(encoding="utf-8")
    stderr = stderr_path.read_text(encoding="utf-8")
    events = [json.loads(line) for line in stdout.splitlines()]
    counts = Counter(event["event"] for event in events)
    print("SMOKE_COUNTS", dict(counts))
    print("SMOKE_EVENTS", json.dumps(events))
    print("SMOKE_STDERR", stderr)
    assert counts == {
        "http.request.completed": 6,
        "document.ingestion.completed": 1,
        "retrieval.completed": 1,
        "mission.completed": 1,
        "tool.completed": 1,
        "llm.completed": 2,
        "citation.verification.completed": 1,
        "semantic.verification.completed": 1,
    }
    assert "Application shutdown complete" in stderr
    for sentinel in (
        "SYNTHETIC_CONTENT_SENTINEL",
        "SYNTHETIC_FILENAME_SENTINEL",
        "SYNTHETIC_OBJECTIVE_SENTINEL",
        "temperaturelimit",
    ):
        assert sentinel not in stdout and sentinel not in stderr
    for event in events:
        if "duration_ms" in event:
            assert event["duration_ms"] >= 0
    execution = [
        e
        for e in events
        if e["event"]
        in {
            "mission.completed",
            "tool.completed",
            "llm.completed",
            "citation.verification.completed",
            "semantic.verification.completed",
        }
    ]
    assert all(e["request_id"] == "smoke-mission" and e["mission_id"] == mid for e in execution)
    assert (
        next(e for e in events if e["event"] == "document.ingestion.completed")["request_id"]
        == "smoke-ingest"
    )
    assert (
        next(e for e in events if e["event"] == "retrieval.completed")["request_id"]
        == "smoke-search"
    )
    http_events = [e for e in events if e["event"] == "http.request.completed"]
    assert Counter(e["status_code"] for e in http_events) == {200: 5, 202: 1}
    assert {e["request_id"] for e in http_events} == {
        "smoke-health",
        "smoke-ingest",
        "smoke-search",
        "smoke-mission",
        "smoke-get",
        "smoke-report",
    }
    assert all("{" in e["route"] or "SYNTHETIC_" not in e["route"] for e in http_events)
    llm_events = [e for e in events if e["event"] == "llm.completed"]
    assert all(
        e["provider"] == "mock"
        and e["input_tokens"] is None
        and e["output_tokens"] is None
        and e["inference_duration_ms"] is None
        and e["request_duration_ms"] >= 0
        for e in llm_events
    )
    citation = next(e for e in events if e["event"] == "citation.verification.completed")
    assert (
        citation["findings_checked"],
        citation["findings_retained"],
        citation["findings_removed"],
    ) == (0, 0, 0)
    semantic = next(e for e in events if e["event"] == "semantic.verification.completed")
    assert semantic["verifier_id"] == "conservative-rules-v1"
    assert semantic["findings_checked"] == semantic["accepted_count"] == 0
    assert '"GET /' not in stdout and '"GET /' not in stderr
    stdout_path.unlink()
    stderr_path.unlink()
    (corpus / "SYNTHETIC_FILENAME_SENTINEL.pdf").unlink()
    corpus.rmdir()
    checkpoints = tmp_path / "data" / "processed" / "checkpoints"
    (checkpoints / f"{mid}.json").unlink()
    checkpoints.rmdir()
    (tmp_path / "data" / "processed").rmdir()
    (tmp_path / "data").rmdir()
