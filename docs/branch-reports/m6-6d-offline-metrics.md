# M6.6d.3: offline application and AI metrics

## Scope and usage

The standard-library `aggregate` function in `src/deepinvestigator/offline_metrics.py`
accepts a sequence of event objects and returns a JSON-serializable summary.
It performs no network operations and is not a production exporter. For example,
from the repository root in PowerShell, inspect the synthetic fixture without
overwriting an evaluation report:

```powershell
uv run python -c "import json; from pathlib import Path; from deepinvestigator.offline_metrics import aggregate; p=Path('tests/fixtures/observability/synthetic_metrics.jsonl'); print(json.dumps(aggregate([json.loads(s) for s in p.read_text(encoding='utf-8').splitlines() if s.strip()]), indent=2, allow_nan=False))"
```

The fixed synthetic [fixture](../../tests/fixtures/observability/synthetic_metrics.jsonl)
contains 50 records across eight event categories. The generated
[synthetic report](m6-6d-synthetic-metrics.json) is separate from the hand-counted
[selected-field oracle](../../tests/fixtures/observability/expected_metrics.json).
Fixture scenarios and independent arithmetic are documented in the
[fixture notes](../../tests/fixtures/observability/README.md).

## Definitions and limitations

- HTTP counts use completion events. Numeric error rate is 4xx/5xx divided by
  valid status samples; observed confirmed failure additionally includes
  unambiguously matched null-status exceptions, divided by all completions.
  Matching requires request ID, service and environment, with log stream used
  only when consistently present. A dataset-unique match is not globally unique.
- Mission domain success, persistence success and end-to-end success have
  separate denominators. Missing persistence is unknown, not failure or success.
- Provider events are attempts, not logical operations. Retry attempts have a
  valid attempt number greater than one; Mock and unknown-provider usage is not
  counted as recognized non-Mock token usage. Observed token sums are not billing.
- Tool, ingestion, retrieval and citation summaries count observed records.
  Reported chunks are not unique chunks; result counts are not Recall@k or
  retrieval quality; the paired citation removal ratio is not hallucination rate.
- Missing/null and invalid measurements are separate; measured zero is retained.
  Empty numeric aggregates and zero-denominator rates are null. Percentiles use
  linear interpolation at `(n-1)*p`; CloudWatch parity is not established.
  Identical-looking records are not deduplicated because no event ID exists.
- Counts are observed records, not guaranteed unique operations. Missing
  telemetry is not proof of health. Abrupt termination and operations outside
  instrumented boundaries may not emit terminal events.

## Synthetic result and accepted validation boundary

The synthetic report is not production reliability, AI quality, live inference
performance or AWS consumption. Its fixture contains 10 HTTP completions,
2 HTTP error events, 8 mission events, 7 provider attempts, 5 tool events,
5 ingestion events, 5 retrieval events and 8 citation events. The selected
independent oracle checks HTTP numeric error 2/4, mission domain success 3/7,
persistence success 3/5, end-to-end success 1/5, provider success 5/7, tool
failures 3/5, six reported chunks, retrieval zero-result 1/3 and citation removal
2/5. These denominators apply only to this fixture.

Per the accepted scope, **178 of 707 output leaf paths** are independently
checked against the selected-field oracle. The remaining **529 paths are not
independently verified**. The comparison does not enforce identical key sets;
the generated report is actual output, not an independent expected-results file.
M6.6d.3 is closed with this documented limitation; M6.6d.4 and Fargate/CloudWatch
validation remain pending. The existing Starlette TestClient and HTTP 422
deprecation warnings remain. M6.3b live Bedrock authorization remains blocked.
