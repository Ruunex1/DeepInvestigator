# Typed multimodal evidence foundation (M5-R6e.2)

## Contracts and compatibility

Evidence retains its existing document fields and IDs. An optional discriminated
`provenance` envelope supports `document`, `analytics`, and `visual_anomaly`.
Absent provenance is omitted by serialization, preserving historical document
payloads and checkpoints. Existing document collectors remain unchanged; the
optional document envelope can carry document/page/passage/source identity.
No Finding or InvestigationReport contract is changed.

Analytics envelopes reuse native query and result definitions, with a stricter
promotion layer: dataset version, manifest digest, source table, query filters,
metric/calculation, typed result, units, valid/missing counts, fraction components,
record IDs/count/digest/truncation and limitations. Record pages retain bounded
rows and total matching count. A truncated provenance digest cannot be recomputed
from its prefix: the native backend remains authoritative for the full digest.

Visual envelopes reuse DetectionResult/DetectorMetadata, carrying opaque asset ID,
SHA256 of inspected bytes, configuration fingerprint, calibration identity when
available, score, threshold/decision, dimensions, distance semantics and limitations.
Missing calibration/threshold is represented as unavailable, not invented.
Localization artifact references are optional; the collector does not persist maps
and therefore emits none. PatchCore scores are distances, not probabilities or
defect diagnoses. No association with synthetic operational records is implied.

## Trusted promotion boundary

The collectors in `services/evidence.py` are explicit, unregistered operations.
They execute exact native analytics tool classes or the exact PatchCore backend,
not caller-supplied result dictionaries, names or subclasses. PatchCore currently
has no native mission tool: its collector is a backend-level foundation only.
This is an application trust boundary, not protection against hostile Python code
that can monkeypatch classes or modify private backend state.

Every batch is validated before appending evidence. IDs are modality-prefixed
SHA256 fingerprints of immutable source/query/model identity; measurements are
payload, so differing measurements for the same identity are rejected rather
than silently assigned another ID. Identical observations deduplicate. Rejected
batches leave accepted evidence intact. SHA256 syntax, finite numbers, record
counts/IDs/digests, dataset identity and decision consistency are validated.
Collectors do not mutate datasets or write visual artifacts.

## Verification boundary and remaining work

A finding citing any analytics or visual evidence is rejected before the existing
text semantic verifier, including mixed document/non-document citations. Storage
and structural citation resolution do not imply sufficient support. R6e.4 must
supply modality-specific verification before such findings can be accepted.
Mission registration, analytics/PatchCore execution wiring and artifact persistence
remain future work. No inference, dataset generation or frozen report updates were
used to validate this foundation; detector outputs are deterministic test doubles.

## Targeted R6e.1 corrections

Cross-round call IDs must be unique. A complete assistant/tool batch must fit the
32-message request capacity before any call from it executes. Non-JSON iterative
finalization now records a diagnostic and abstains, matching malformed JSON safety.
Retained checkpoint conversation and pending cursors are checked for consistency.
Durable completed results are still not replayed; ambiguous in-flight execution
still fails closed. Legacy retries retain per-completion behavior, whereas opt-in
iteration shares a mission-wide retry allowance. No orchestration redesign.
