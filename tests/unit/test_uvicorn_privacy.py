"""Exercise logging against a real loopback Uvicorn subprocess."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx


def test_real_uvicorn_redacts_access_and_exception_data(tmp_path: Path) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if not k.startswith("AWS_")}
    env["DEEPINVESTIGATOR_LLM_PROVIDER"] = "mock"
    env["DEEPINVESTIGATOR_DOCUMENT_STORAGE"] = "local"
    env["PYTHONPATH"] = str(Path.cwd() / "tests") + os.pathsep + str(Path.cwd() / "src")
    stdout_file = (tmp_path / "stdout.log").open("w+", encoding="utf-8")
    stderr_file = (tmp_path / "stderr.log").open("w+", encoding="utf-8")
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "privacy_uvicorn_app:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=tmp_path,
        env=env,
        stdout=stdout_file,
        stderr=stderr_file,
        text=True,
    )
    try:
        base = f"http://127.0.0.1:{port}"
        with httpx.Client(timeout=1, trust_env=False) as client:
            for _ in range(100):
                try:
                    response = client.get(base + "/health")
                    break
                except httpx.TransportError:
                    if process.poll() is not None:
                        raise AssertionError("Uvicorn exited during startup") from None
                    time.sleep(0.1)
            else:
                raise AssertionError("Uvicorn did not start")
            assert response.status_code == 200
            response = client.get(
                base + "/privacy/SYNTHETIC_PATH_SECRET?value=SYNTHETIC_QUERY_SECRET",
                headers={
                    "Authorization": "Bearer SYNTHETIC_AUTH_SECRET",
                    "Cookie": "id=SYNTHETIC_COOKIE_SECRET",
                    "X-Request-ID": "invalid id",
                },
            )
            assert response.status_code == 200 and response.headers["X-Request-ID"] != "invalid id"
            response = client.post(
                base + "/v1/missions", json={"objective": "SYNTHETIC_BODY_SECRET"}
            )
            assert response.status_code == 202
            response = client.get(base + "/privacy-error", headers={"X-Request-ID": "error-id"})
            assert response.status_code == 500
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        stdout_file.close()
        stderr_file.close()
    stdout = (tmp_path / "stdout.log").read_text(encoding="utf-8")
    stderr = (tmp_path / "stderr.log").read_text(encoding="utf-8")
    assert process.poll() is not None
    for secret in (
        "SYNTHETIC_PATH_SECRET",
        "SYNTHETIC_QUERY_SECRET",
        "SYNTHETIC_AUTH_SECRET",
        "SYNTHETIC_COOKIE_SECRET",
        "SYNTHETIC_BODY_SECRET",
        "SYNTHETIC_EXCEPTION_SECRET",
    ):
        assert secret not in stdout
        assert secret not in stderr
    events = [json.loads(line) for line in stdout.splitlines() if line.startswith("{")]
    requests = [event for event in events if event["event"] == "http.request.completed"]
    assert len(requests) == 4
    assert any(event["route"] == "/privacy/{identifier}" for event in requests)
    errors = [event for event in events if event["event"] == "http.request.error"]
    assert len(errors) == 1
    assert any(
        event["request_id"] == "error-id" and event["status_code"] is None for event in requests
    )
    assert any(
        event["event"] == "http.request.error"
        and event["request_id"] == "error-id"
        and event["error_type"] == "unhandled_exception"
        for event in events
    )
    assert '"GET /' not in stdout and '"GET /' not in stderr
    assert "ERROR" in stderr and "Unhandled ASGI exception (details redacted)" in stderr
