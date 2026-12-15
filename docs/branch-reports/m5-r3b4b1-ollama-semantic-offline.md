# M5-R3b.4b.1 — Ollama semantic verifier, offline implementation

## Scope and fixed protocol

At this offline implementation checkpoint, **no Ollama inference, warmup or
benchmark had been run**. The subsequent user-initiated dev-01 run and its
measured results are documented in the [development comparison](m5-r3b4b2-ollama-semantic-dev.md).
The 36-case development dataset, existing metric
denominators and case order remain unchanged. No held-out cases were inspected
or scored. Rules remain the CLI and mission default; no model is promoted.

The next run is pinned to installed `llama3:instruct` digest
`365c0bd3c000a25d28ddbf732fe1c6add414de7275464c4e4d1c3b5fcb5d8ad1`
and Ollama `0.12.10`. Read-only `/api/version`, `/api/tags` and `/api/ps` checks
must pass before any request; a missing/changed model or already loaded model
stops the cold experiment. The local metadata previously showed Llama 3 8B,
Q4_0, 8,192-token native context and 4,661,224,676 bytes of storage. This
implementation does not download or manage weights.

| Fixed option | Value |
|---|---:|
| `temperature`, `seed` | `0`, `42` |
| `num_ctx`, `num_predict` | `2048`, `128` |
| `num_gpu`, `num_thread` | `0`, `4` |
| `truncate`, `shift` | `false`, `false` |
| `keep_alive`, request timeout | `5m`, `180` seconds |
| Prompt version | `ollama-semantic-v1` |

The prompt SHA-256 is computed from its version, system text and closed JSON
Schema; the current value is
`c589c78bdd4b6e61528569af3262a277274c15c6a823df80cdd9c492d9c5e14e`.
The run records this digest and verifier/provider/runner source hashes.
Temperature zero plus a seed does not guarantee bit-for-bit deterministic
generation. The installed Ollama 0.12.10 API contract supports `format`,
`options`, `keep_alive`, `truncate`, `shift`, `num_gpu` and `num_thread`; the
adapter sends the fixed settings only in its opt-in structured mode. Its
ordinary mission request payload remains unchanged.

## Verifier and safeguards

The verifier sends a system instruction and one JSON-serialized user message
containing only claim and all cited excerpts. It forbids tools, retrieval,
external knowledge, conversation history and free-text rationale. Evidence is
explicitly untrusted data; instruction-like evidence is serialized as data,
not acted on by application code. A closed two-field response schema permits
only `verdict` and `relevant_evidence_ids`. The application validates the JSON,
enum, ID membership and definitive-verdict attribution; it restores input ID
order. Empty evidence returns semantic insufficiency without a model call.
Malformed, incomplete, capped or wrong-model responses are operational errors,
and retryable provider failures/timeouts are unavailable. No fallback is used.

The preflight context bound uses UTF-8 bytes for the serialized messages plus
a 256-token chat-template reserve and 128 output tokens. **It is a conservative
estimate, not exact tokenization.** The server must also reject over-context
requests because truncation and context shifting are disabled. The prompt
asks for abstention on insufficient or conflicting evidence, but JSON Schema
and instructions cannot guarantee semantic correctness or prompt-injection
resistance. Fake-response tests do not establish model behavior.

## Measurement prepared for a future authorized run

The CLI checks an 8 GiB available-physical-RAM gate before contacting Ollama.
A separate synthetic warmup records wall-clock cold request time and server
`load_duration` without entering scored results. The existing runner measures
all 36 warm request latencies and semantic/operational outcomes. A separate
ignored runtime record measures total duration through report writing. A
Windows sampler records client and Ollama-named daemon/runner PIDs, working
sets, private bytes and maximum simultaneous sampled working set every 250 ms.
It stops after evaluation and before report serialization; brief peaks may be
missed. A separate runner PID/name must be identified in the future run before
claiming a runner-specific memory measurement; the sampler cannot prove that
from an unloaded-model smoke check. Shared pages may appear in multiple
process working sets. These
external-process measurements are not directly comparable with the in-process
MiniLM/DeBERTa peak working sets. HTTP timeouts bound socket operations, not a
strict end-to-end wall-clock deadline; a hung runner remains a stop condition.

The command subsequently used by the user for dev-01, after sufficient RAM
became available, was:

```powershell
uv run --no-sync python scripts/run_semantic_development_evaluation.py --backend ollama --threads 4 --output-dir data/processed/m5-r3b4-ollama-dev-01
```

The output directory must be fresh. Runtime records and model data stay under
ignored `data/processed/`. Stop on digest/version mismatch, occupied model,
low RAM, context overflow, malformed output, operational failures or heavy
paging; do not tune the prompt from individual case outcomes. No dependency
manifest changed. At the offline checkpoint, the previous Ollama inventory
found 2.10 GiB available RAM and a later read-only sample found 5.74 GiB,
both below the 8 GiB gate; inference was deferred until the later dev-01 run.
Available RAM varies over time.

## Offline validation

Focused mock-only tests passed (91 tests; the two documented held-out-candidate
tests were deselected). They cover default-provider and mission compatibility,
fixed request construction, typed verdicts, attribution, failure paths and the
low-RAM gate. They cannot establish actual model behavior or injection
resistance. Ruff lint, changed-file formatting and mypy passed. A read-only
Windows process-memory sampler smoke check observed the client and the local
Ollama application/daemon without loading a model. Historical reports and the
frozen semantic held-out files were checked by Git blob identity only, without
opening their cases.
