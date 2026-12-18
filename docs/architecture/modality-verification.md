# Deterministic modality verification and reporting (R6e.4)

## Additive finding contract

Legacy findings retain statement/kind/evidence_ids/confidence, with no serialized
claim field when absent. Optional discriminated claims support:

- `document`: a bounded statement, identical to the outer statement; existing text
  semantic verification still applies.
- `analytics`: `scope="observed_sample"` and an `observation` using AnalyticsProvenance.
  Only statistics results are implemented; record-page assertions abstain.
- `visual_anomaly`: an `observation` using VisualProvenance; no diagnosis, probability,
  localization or relationship claim types exist.

Each native provider observation now has its own evidence_id, including grouped
statistics. Copy the observation without evidence_id into claim.observation and
cite that ID. Extra claim fields and unsupported type/scope values are rejected.
Iterative finalization instructions expose the supported schema. Defaults retain
historical prompt behavior; legacy document reports/checkpoints remain compatible.

## Verification rules

Structural citation validation precedes routing. Analytics/visual claims require
exactly one resolving citation of the correct modality. Complete observation
snapshots are revalidated and compared against recorded evidence: dataset/manifest,
table, metric/query/calculation, filters/group, value/unit, fractions, valid/missing
counts, record IDs/count/digest, sample restrictions; or asset/content identity,
detector/configuration/calibration, score/threshold/decision and semantics.
No SQL, backend reexecution, regex number extraction or inference is used.

Integers compare exactly (including type). Finite floating values use absolute
error <= min(1e-6, max(1e-9, abs(recorded_value)*1e-9)). The cap prevents large
values receiving arbitrarily large tolerance. Public values always come from the
recorded evidence, not the approximately matching proposed value. Empty numeric
values abstain; counts of zero can be supported. Decision consistency requires
calibration whenever a threshold/decision is asserted. Uncalibrated score-only
observations can state only the recorded distance and unavailable decision.

Diagnostics distinguish unsupported contracts/relationships, contradictions,
invalid inputs/checkpoints and operational errors. Document semantic unavailability
retains its existing diagnostics. Mixed citations and causal/cross-dataset claims
are unsupported. MVTec and synthetic factory records are never implicitly linked.

## Grounded report guarantees

Only verified findings enter report and summary. Numerical/visual statement, kind
and confidence supplied by the provider are replaced with a deterministic observed
fact, kind=observation and no confidence. Thus valid structured data cannot smuggle
an unrelated free-text claim into public prose. Reports include missingness,
sampling restrictions and detector score semantics from verified provenance.
Sample inspection rates explicitly are not population defects. No model-generated
summary/title/auxiliary field is accepted. No verified findings produces the
existing insufficient-evidence summary with verification diagnostics in limitations.
Checkpoint candidates pass structural and modality verification again on resume.

## CI and separate local validation

Integration tests now use temporary generated fixture tables/manual bytes through
real FactoryAnalytics; they do not depend on ignored datasets, weights or private
catalogs. Only temporary fixtures are generated; operational data is untouched.
Vision loader/observations are deterministic doubles, not ML inference.

Optional existing-dataset validation remains separate from default CI:

```powershell
uv run python scripts/validate_multimodal_analytics.py data/synthetic/factory-operational-v1
```

This validates existing hashes, native records/rates/grouped-count promotion, prints
identity/counts, and closes SQLite without modifying the dataset. SQLite remains
read-only with locked cross-thread access. Application initialization failures now
also close an already-created analytics backend; lifespan shutdown retains cleanup.

## Remaining R6e.5 requirements

Evaluate supported typed claims end-to-end on versioned reference missions, including
abstentions and adversarial mismatches, and publish actual metrics/limitations.
No frozen benchmark was updated here. Snapshot verification proves consistency with
a recorded native observation, not detector accuracy, dataset authenticity across
hostile checkpoint edits, causal validity, or real-world associations. Multi-evidence
relationships, record-page claims, localization and live artifact validation remain
unsupported or unverified. Local JSON checkpoints remain a trusted storage boundary.

## R6e.5 closure status

The scripted end-to-end integration scope is now validated: 20/20 expected outcomes,
10/10 supported findings retained, 10/10 unsupported rejected, and two deterministic
runs matching after timing removal. See [public evaluation](../../evals/reports/multimodal_dev_v1.md)
and [closure/PR scope](../branch-reports/m5-r6e-multimodal-closure.md).
The earlier R6e.5 requirements above are satisfied for scripted integration only;
real generative model evaluation and independent annotation remain R7. One separate
real native PatchCore CPU smoke passed; it is not part of scripted detector metrics.
