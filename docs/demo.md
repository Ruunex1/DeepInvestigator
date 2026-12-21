# Reproducible portfolio demonstrations

Two distinct demonstrations are available. **Demo A** is a lightweight local
Mock mission that you can run without private data or a model server. **Demo B**
is a read-only walkthrough of already-published scripted multimodal results;
it is not a live generative-LLM demonstration.

## Demo A — local mission lifecycle

### Prerequisites and commands

Install [uv](https://docs.astral.sh/uv/) and use Python 3.12. Start from the
repository root in a clean shell with no `DEEPINVESTIGATOR_*` overrides. Set
the Mock/local defaults explicitly, and disable AWS instance metadata access:

```sh
# POSIX shell
export AWS_EC2_METADATA_DISABLED=true
export DEEPINVESTIGATOR_LLM_PROVIDER=mock
export DEEPINVESTIGATOR_DOCUMENT_STORAGE=local
uv sync --locked
uv run --no-sync python scripts/demo_m1.py
```

In Windows PowerShell, use these environment assignments before the same two
`uv` commands:

```powershell
$env:AWS_EC2_METADATA_DISABLED = "true"
$env:DEEPINVESTIGATOR_LLM_PROVIDER = "mock"
$env:DEEPINVESTIGATOR_DOCUMENT_STORAGE = "local"
uv sync --locked
uv run --no-sync python scripts/demo_m1.py
```

The default configuration additionally uses hashing-dense retrieval,
conservative Rules verification and non-iterative execution. It does not
load MiniLM, PatchCore or a VLM. If your shell already has experimental
`DEEPINVESTIGATOR_*` settings (especially `DEEPINVESTIGATOR_MISSION_*`), clear
them before running; the validation described below used a cleaned process
environment. No AWS credentials, local PDFs, private manifests, MVTec images,
model weights or external LLM server are needed.

### Observed output and lifecycle

In a Windows **tracked-source export with only M7 documentation overlaid**,
`uv sync --locked` exited 0 in **21.505 s** with a fresh project environment and
uv cache. `uv run --no-sync python scripts/demo_m1.py` exited 0 in **6.432 s**.
The run used CPython **3.12.16** and uv **0.13.10**. These are one-machine
measurements, not installation or latency guarantees. This was an export,
**not a literal fresh clone**.

The script printed the following Python-dictionary excerpt; only the
per-run UUID has been replaced:

```text
{'mission_id': '<generated UUID>', 'summary': 'Insufficient verified evidence to establish a conclusion.', 'findings': [], 'evidence': [], 'limitations': ['Workflow uses only allow-listed tools.']}
```

The generated checkpoint recorded `status=completed`, `stage=complete`,
`provider_name=mock`, `model_id=mock-model`, one successful
`echo_objective` tool result, eight workflow steps and one charged tool call.
The report contains `mission_id`, `summary`, `findings`, `evidence` and
`limitations`; evidence and finding counts are **0**. The script submits a
synthetic objective through FastAPI's test client and reads the report after
the bounded mission workflow completes. It demonstrates API and workflow
lifecycle behavior, **not successful evidence-grounded industrial reasoning**.

The run created a project-local `.venv/`, one JSON checkpoint under
`data/processed/checkpoints/`, and Python `__pycache__/` directories. The
isolated uv cache was outside the export. No project model cache or corpus
was created. For cleanup, remove only the checkpoint created by your run;
remove the project-local virtual environment and cache only if you no longer
need them. Do not delete pre-existing mission data in a working checkout.

### Optional interactive API

The same exported environment was also started with the documented Uvicorn
entry point, bound only to loopback:

```sh
uv run --no-sync uvicorn deepinvestigator.api.app:app --reload --host 127.0.0.1 --port 8765
```

`GET /health`, `GET /docs` and `GET /openapi.json` each returned HTTP **200**;
health reported `{"status":"ok"}` and OpenAPI identified `DeepInvestigator AI`.
Stop the server with Ctrl+C. For future manual checks, use a short HTTP
timeout, for example `Invoke-WebRequest -TimeoutSec 5` on PowerShell. This
optional check validates local API startup and documentation only; it does not
submit an additional mission. After this task's interrupted stop command,
port 8765 had no listener and both observed Uvicorn process IDs were absent.

### Troubleshooting

- If `uv` is not recognized in a newly opened Windows terminal, reopen the
  terminal after installation and confirm `uv --version`.
- If `uv sync --locked` cannot reach the package index, retry when network
  access is available; do not change dependency versions or the lockfile to
  work around a transient installation failure.
- If application startup unexpectedly asks for a model, S3 or Bedrock,
  inspect and clear inherited `DEEPINVESTIGATOR_*` settings, then rerun the
  Mock/local commands above.
- If a previous mission left checkpoints, identify your new mission ID from
  the script output before inspecting or removing a checkpoint.

## Demo B — published evidence and verification walkthrough

The [scripted multimodal report](../evals/reports/multimodal_dev_v1.md),
[versioned case specification](../evals/datasets/multimodal_dev_v1.json) and
[sanitized case-level output](../evals/reports/multimodal_dev_v1_final_a.json)
are the sources below. They exercise the real API, native PDF retrieval,
fictional CSV analytics, evidence propagation and verification. **Tool choices
and candidate findings came from a scripted provider; most visual outputs
were simulated.** No evaluation was rerun for this guide.

| Published case | Evidence path and candidate | Verified outcome |
| --- | --- | --- |
| `combined` | A generated PDF supplied the 80 °C manual passage; `calculate_statistics` supplied a native inspection sample; `inspect_image` supplied a **simulated** PatchCore observation. The scripted provider proposed three cited findings, including unsupported causal prose attached to typed analytics and visual claims. | Three evidence items and three accepted findings. The document citation resolved and the fixture-text verifier accepted the manual statement. Typed checks matched the native observations, then replaced the causal prose with deterministic statements: sampled inspection rate **3/36**, and simulated anomaly distance **2.0** against threshold **1.0**. These observations do not establish cause or link the fictional records to MVTec. |
| `wrong_value` | One native analytics evidence item was collected. The scripted candidate cited it but supplied an observation value of **999.0**. | The citation resolved, but typed snapshot comparison rejected the mismatched value: **one proposed, zero accepted**. A valid evidence ID alone was not enough to publish the claim. |

The public JSON preserves candidate and accepted findings, evidence IDs,
modality provenance, tool counts and outcome flags. The `combined` document
verifier in this scripted evaluation is an exact fixture-text double, **not**
an NLI model. This walkthrough demonstrates software integration and a
fail-closed verification boundary, not autonomous reasoning or real visual
generalization. The separate [partial real-generative campaign](../evals/reports/real_multimodal_r7_final_partial.md)
attempted three of six cases and functionally completed none.
