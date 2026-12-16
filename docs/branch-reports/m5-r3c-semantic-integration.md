# M5-R3c semantic mission integration

The mission service now validates citations structurally, sends each candidate
claim with only its cited passages from trusted mission evidence to a typed
semantic verifier, and retains only completed `supported` results. It rejects
contradictions, abstains on insufficient evidence, and fails closed on backend
errors, unavailability, malformed results, and unknown returned evidence IDs.
No additional generative LLM call is used. Existing budgets and JSON checkpoints
remain in place; only accepted findings are persisted as conclusions.

`DEEPINVESTIGATOR_SEMANTIC_BACKEND=rules` is the default. Explicitly select
`guarded-minilm-v2` for the experimental neural backend, with the existing
`semantic-nli` extra and pinned local snapshot. The optional
`DEEPINVESTIGATOR_SEMANTIC_SNAPSHOT` and `DEEPINVESTIGATOR_SEMANTIC_THREADS`
settings choose its location and CPU threads. Application construction loads
the model once and does not download weights or fall back on failure. Tests can
inject a `SemanticVerifier` without neural dependencies.

Report summaries are deterministic concatenations of accepted finding
statements and evidence IDs. If none are accepted, the summary says verified
evidence is insufficient. Limitations distinguish semantic abstention and
contradiction from operational failure. Existing report fields are unchanged.
Structured logs contain verifier identity, verdict/status and acceptance counts,
and elapsed verification time, but no claim or passage text.

Focused API tests use the synthetic PDF, scripted provider, injected verifiers,
and one real Conservative Rules case. They cover supported, contradicted,
insufficient, unavailable, error, malformed and unknown-ID outcomes, structural
rejection, cited-only input, provider-text exclusion, and checkpoint/report
consistency. No datasets, thresholds, or historical evaluation reports changed.

## Compatibility review

The targeted pre-fix run confirmed five failures: the deployment observability
smoke's exact event count; the pre-populated-finding observability test; two
Bedrock partial-summary assertions; and native workflow reproducibility. The
separate historical mission workflow evaluation tests passed. The event and
summary changes were intentional contract changes, so their assertions now
cover the new semantic event, redaction, grounded partial summary, failure
status and diagnostics. The pre-populated-finding failure exposed a lifecycle
regression: checkpoint findings are now retained as *candidates* across resume
but removed from public findings until structural and semantic re-verification.
An added resume test checks both accepted and rejected checkpoint candidates.

The frozen native V2 evaluation measures structural citation behavior, not
semantic grounding. Its app construction now explicitly injects a local
`_StructuralOnlyVerifier`, scoped to that historical evaluator only; the
production default remains Conservative Rules. No frozen dataset, report,
fingerprint or baseline expectation was rewritten. New source changes naturally
change the fingerprint of any *new* run, so a new report must not be presented
as byte-identical to the historical frozen report.

The affected compatibility and semantic tests passed after these fixes.
Changed-file Ruff lint and formatting, `mypy src`, and Git diff checks were run.
The full repository suite was intentionally not run.

Limitations: Rules has narrow exact-match coverage. Guarded MiniLM V2 is
**experimental and not production-certified**: the provisional held-out set
showed residual unsafe acceptance (1/21) and low supported recall (2/9).
Mission-level integration tests do not establish production reliability or
replace independent human validation. The workflow remains synchronous and
has no new semantic-verification timeout beyond its existing mission budget.
