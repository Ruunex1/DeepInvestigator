"""Classify AWS CLI failures without emitting untrusted stderr or identifiers."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

_SERVICE_ERROR = re.compile(r"An error occurred \(([A-Za-z][A-Za-z0-9]{0,63})\)")
_REJECTION_CODES = frozenset(
    {
        "AccessDenied",
        "AccessDeniedException",
        "ClientException",
        "ClusterNotFoundException",
        "InvalidParameterException",
        "ResourceNotFoundException",
        "ThrottlingException",
        "UnauthorizedOperation",
    }
)


def classify(exit_code: int, stderr: str) -> dict[str, str]:
    """Return only fixed categories and allowlisted service error codes."""
    if exit_code == 252:
        normalized = stderr.lower()
        if "unknown options:" in normalized:
            code = "CLI_UNKNOWN_OPTION"
        elif "invalid json" in normalized:
            code = "CLI_INVALID_JSON"
        elif "error parsing parameter" in normalized:
            code = "CLI_PARAMETER_PARSE"
        elif "parameter validation failed" in normalized:
            code = "CLI_PARAMETER_VALIDATION"
        else:
            code = "CLI_SYNTAX_OR_PARAMETER"
        return {
            "category": "client_validation",
            "code": code,
            "detail": "The CLI reported invalid syntax or parameters before the command ran.",
        }
    if exit_code == 253:
        return {
            "category": "client_configuration",
            "code": "CLI_CONFIGURATION",
            "detail": "The CLI reported an invalid local environment or configuration.",
        }
    if exit_code == 254:
        match = _SERVICE_ERROR.search(stderr)
        code = match.group(1) if match else ""
        if code in _REJECTION_CODES:
            return {
                "category": "service_rejection",
                "code": code,
                "detail": "The CLI reported an explicit service error response.",
            }
        return {
            "category": "service_error",
            "code": "OTHER_SERVICE_ERROR",
            "detail": "The CLI reported a service error; the launch outcome requires review.",
        }
    return {
        "category": "ambiguous_failure",
        "code": "OUTCOME_UNKNOWN",
        "detail": "The CLI did not establish a reliable launch outcome.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exit-code", type=int, required=True)
    parser.add_argument("--stderr-file", type=Path, required=True)
    args = parser.parse_args()
    try:
        with args.stderr_file.open("rb") as stream:
            stderr = stream.read(65536).decode("utf-8", errors="replace")
    except OSError:
        result = {
            "category": "diagnostic_unavailable",
            "code": "OUTCOME_UNKNOWN",
            "detail": "The protected diagnostic file could not be read.",
        }
    else:
        result = classify(args.exit_code, stderr)
    print(json.dumps(result, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
