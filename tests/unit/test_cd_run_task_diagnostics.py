"""Offline regression tests for RunTask diagnostics and cleanup safety."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from runpy import run_path

import pytest

_diagnostics = run_path(
    str(Path(__file__).resolve().parents[2] / "scripts/cd_run_task_diagnostics.py")
)
classify = _diagnostics["classify"]


@pytest.mark.parametrize(
    ("exit_code", "stderr", "category", "code"),
    [
        (252, "Unknown options: --bad", "client_validation", "CLI_UNKNOWN_OPTION"),
        (252, "Invalid JSON", "client_validation", "CLI_INVALID_JSON"),
        (252, "Error parsing parameter", "client_validation", "CLI_PARAMETER_PARSE"),
        (253, "credentials unavailable", "client_configuration", "CLI_CONFIGURATION"),
        (
            254,
            "An error occurred (AccessDeniedException) when calling the RunTask operation",
            "service_rejection",
            "AccessDeniedException",
        ),
        (
            254,
            "An error occurred (ServerException) when calling the RunTask operation",
            "service_error",
            "OTHER_SERVICE_ERROR",
        ),
        (255, "Read timeout on endpoint", "ambiguous_failure", "OUTCOME_UNKNOWN"),
    ],
)
def test_classification_is_allowlisted_and_never_echoes_stderr(
    exit_code: int, stderr: str, category: str, code: str
) -> None:
    sensitive = "SYNTHETIC_PRIVATE_SENTINEL"
    result = classify(exit_code, f"{stderr} {sensitive}")
    assert result["category"] == category and result["code"] == code
    assert sensitive not in json.dumps(result)


def test_unrecognized_service_code_never_appears_in_output() -> None:
    result = classify(254, "An error occurred (SYNTHETICSECRETCODE) when calling RunTask")
    assert result["category"] == "service_error"
    assert "SYNTHETICSECRETCODE" not in json.dumps(result)


def test_missing_diagnostic_file_emits_only_fixed_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "SYNTHETIC_PRIVATE_SENTINEL"
    monkeypatch.setattr(
        sys,
        "argv",
        ["cd_run_task_diagnostics.py", "--exit-code", "255", "--stderr-file", str(missing)],
    )
    assert _diagnostics["main"]() == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["category"] == "diagnostic_unavailable"
    assert "SYNTHETIC_PRIVATE_SENTINEL" not in captured.out + captured.err


def test_workflow_uses_supported_flag_and_sanitizes_failure() -> None:
    workflow = Path(".github/workflows/cd.yml").read_text(encoding="utf-8")
    assert "--disable-execute-command" in workflow
    assert "--no-enable-execute-command" not in workflow
    assert '2>"$RUNNER_TEMP/run-task.stderr"' in workflow
    assert "python3 scripts/cd_run_task_diagnostics.py" in workflow


def _aws_skeleton(flag: str, network: str, tmp_path: Path) -> subprocess.CompletedProcess[str]:
    aws = shutil.which("aws")
    if aws is None:
        pytest.skip("AWS CLI is not installed")
    env = {key: value for key, value in os.environ.items() if not key.startswith("AWS_")}
    env.update(
        {
            "AWS_CONFIG_FILE": str(tmp_path / "missing-config"),
            "AWS_SHARED_CREDENTIALS_FILE": str(tmp_path / "missing-credentials"),
            "AWS_EC2_METADATA_DISABLED": "true",
            "AWS_PAGER": "",
        }
    )
    return subprocess.run(
        [
            aws,
            "--cli-connect-timeout",
            "5",
            "--cli-read-timeout",
            "10",
            "ecs",
            "run-task",
            "--cluster",
            "synthetic-cluster",
            "--task-definition",
            "synthetic-family:3",
            "--capacity-provider-strategy",
            "capacityProvider=FARGATE,weight=1",
            "--count",
            "1",
            flag,
            "--network-configuration",
            network,
            "--overrides",
            json.dumps({"cpu": "512", "memory": "1024"}),
            "--started-by",
            "ci-123456789-1",
            "--client-token",
            "ci-123456789-1",
            "--region",
            "eu-north-1",
            "--no-sign-request",
            "--endpoint-url",
            "http://127.0.0.1:9",
            "--generate-cli-skeleton",
            "output",
        ],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=False,
    )


def test_run_task_cli_flag_and_json_parse_offline(tmp_path: Path) -> None:
    network = json.dumps(
        {
            "awsvpcConfiguration": {
                "subnets": ["subnet-0123456789abcdef0"],
                "securityGroups": ["sg-0123456789abcdef0"],
                "assignPublicIp": "ENABLED",
            }
        }
    )
    original = _aws_skeleton("--no-enable-execute-command", network, tmp_path)
    assert original.returncode == 252
    assert "Unknown options" in original.stderr and "--no-enable-execute-command" in original.stderr
    corrected = _aws_skeleton("--disable-execute-command", network, tmp_path)
    assert "Unknown options" not in corrected.stderr
    if corrected.returncode != 0:
        # Some AWS CLI versions reject their own generated output example.
        assert "Parameter validation failed" in corrected.stderr
        assert "tasks[0]" in corrected.stderr
    invalid_json = _aws_skeleton("--disable-execute-command", "{invalid-json}", tmp_path)
    assert invalid_json.returncode == 252
    assert "Invalid JSON" in invalid_json.stderr or "Error parsing parameter" in invalid_json.stderr


def _cleanup_script() -> str:
    workflow = Path(".github/workflows/cd.yml").read_text(encoding="utf-8")
    section = workflow.split("      - name: Stop and verify task cleanup\n", 1)[1]
    script = section.split("        run: |\n", 1)[1]
    return "\n".join(line[10:] for line in script.splitlines() if line.startswith("          "))


@pytest.mark.skipif(
    os.name == "nt" and not Path("C:/Program Files/Git/bin/bash.exe").exists(),
    reason="Git Bash is unavailable",
)
def test_cleanup_paths_with_stubbed_aws(tmp_path: Path) -> None:
    bash = "C:/Program Files/Git/bin/bash.exe" if os.name == "nt" else shutil.which("bash")
    if bash is None:
        pytest.skip("Bash is unavailable")
    if os.name == "nt":
        temp = "/" + tmp_path.drive[0].lower() + tmp_path.as_posix()[2:]
    else:
        temp = str(tmp_path)
    env = dict(
        os.environ,
        RUNNER_TEMP=temp,
        GITHUB_RUN_ID="123",
        GITHUB_RUN_ATTEMPT="1",
        AWS_REGION="eu-north-1",
        ACCOUNT_ID="000000000000",
        ECS_CLUSTER="fictional",
    )

    def run(prefix: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [bash],
            input=prefix + "\n" + _cleanup_script(),
            capture_output=True,
            text=True,
            env=env,
            timeout=15,
            check=False,
        )

    guard = "aws() { echo UNEXPECTED_CALL >&2; return 97; }"
    not_attempted = run(guard)
    assert not_attempted.returncode == 0 and "not attempted" in not_attempted.stdout
    assert "UNEXPECTED_CALL" not in not_attempted.stderr
    (tmp_path / "deepinvestigator-launch-attempted").touch()
    unknown = run(guard)
    assert unknown.returncode != 0 and "outcome is unknown" in unknown.stdout
    assert "termination verified" not in unknown.stdout.lower()
    assert "UNEXPECTED_CALL" not in unknown.stderr
    (tmp_path / "deepinvestigator-task-arn").write_text(
        "arn:aws:ecs:eu-north-1:000000000000:task/fictional/synthetic\n", encoding="utf-8"
    )
    success = run(
        """aws() { case "$*" in *describe-tasks*) echo '{}';; esac; return 0; }
jq() { return 0; }
sleep() { :; }"""
    )
    assert success.returncode == 0 and "termination verified" in success.stdout.lower()
    marker = tmp_path / "deepinvestigator-stopped-verified"
    assert marker.exists()
    marker.unlink()
    failed = run("aws() { return 1; }; jq() { return 1; }; sleep() { :; }")
    assert failed.returncode != 0 and "cleanup unverified" in failed.stdout.lower()
    assert not marker.exists()
