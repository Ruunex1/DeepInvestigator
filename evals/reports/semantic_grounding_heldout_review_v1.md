# Semantic-grounding held-out review (provisional)

**Status:** frozen for experimental evaluation; no held-out evaluation has been performed. This is an annotation review, not independent human review.

## Changes and rationale

- sh_002: changed the claim to “At the time of inspection, the receiver contained two litres.” This explicitly asserts actual contents; “Receiver capacity: 2000 mL” gives only capacity, so `insufficient_evidence` remains appropriate.
- sh_012: corrected category to `numeric_contradiction`; 300 kPa versus 500 kPa is a direct numerical mismatch, not a unit conversion. Verdict unchanged.
- All other verdicts/rationales retained. Opaque case IDs and case order are preserved.

## Duplicate and leakage review

- Exact duplicate request signatures (normalized claim plus ordered evidence text): none within the reviewed dataset; none against development.
- Semantic near-duplicates / shared patterns: sh_013 and sg_015 both test incompatible measurement dimensions (heater power in kW versus claimed current in A; development limit in amperes versus claimed volts). They are not exact duplicates and require different domain distinctions. sh_003 shares temporal-order reasoning with sg_008 and sg_022 (event ordering from timestamps), but uses different entities/events. sh_002 and sg_016 both mention capacity/volume units, but one tests capacity-versus-current-contents sufficiency and the other a magnitude/unit contradiction.
- Original sh_001–sh_030 identifiers were class-blocked by ranges. The reviewed copy has opaque IDs and shuffled order. Category labels still expose task type and some may correlate with verdict; evaluator input isolation must continue to exclude category/reference fields.

## Validation and distribution

- UTF-8 decode passed; no BOM. Entire reviewed envelope and all 30 cases validated with a strict Pydantic model using the existing `VerificationRequest` and `SemanticReference` contracts; unique opaque IDs and fixed case count verified.
- The existing `load_semantic_dataset` cannot load this held-out dataset as-is: its contract is development-only (`semantic-grounding-dev-v1`, `development`, `sg_###`). No application code was changed. Thus typed data contracts are validated, but direct loader compatibility is not available without broadening that loader.
- Class counts: `supported` 9, `contradicted` 10, `insufficient_evidence` 11 (n=30); balance was not forced.

## Original-to-reviewed case ID mapping

| Original | Reviewed |
|---|---|
| sh_001 | h_2de534d52058 |
| sh_002 | h_29171d2eb5d0 |
| sh_003 | h_9920bf391d22 |
| sh_004 | h_4222d624ec21 |
| sh_005 | h_15a95fa6ffff |
| sh_006 | h_c2e8b5b21d78 |
| sh_007 | h_c7d1b36ce835 |
| sh_008 | h_199698847c50 |
| sh_009 | h_a72a1100b6cc |
| sh_010 | h_5b184e7aa7f4 |
| sh_011 | h_a43af9578d0b |
| sh_012 | h_9a7b124b1b6c |
| sh_013 | h_81e27c077bf7 |
| sh_014 | h_68d15624e1fc |
| sh_015 | h_b2419cff3ba1 |
| sh_016 | h_871a2117a7e0 |
| sh_017 | h_66c4d14f2b1d |
| sh_018 | h_8758c7a0ddf4 |
| sh_019 | h_d16d4e757a08 |
| sh_020 | h_b6e68c4e6a30 |
| sh_021 | h_c9ea7dbb0fcf |
| sh_022 | h_0fa96a44acb5 |
| sh_023 | h_891999fae2b3 |
| sh_024 | h_71eac08ec3e2 |
| sh_025 | h_af928b105285 |
| sh_026 | h_3c6691a5afd2 |
| sh_027 | h_dbe44e43c7e4 |
| sh_028 | h_887a6b1fab05 |
| sh_029 | h_ed172bb04d00 |
| sh_030 | h_0ab99034df25 |

## Integrity and limitations

- Frozen dataset path: `evals/datasets/semantic_grounding_heldout_reviewed_provisional_v1.json`.
- SHA-256: `25840e2479ad825553e97e9211752a81e31affb2448424aa37a34a6adf54b2fc`
- Class distribution: 9 supported, 10 contradicted, 11 insufficient evidence (30 cases total).
- Evaluation restrictions: do not use this held-out set for model/verifier tuning; preserve the frozen bytes and case order; keep labels and rationales out of verifier inputs; any evaluation must be separately specified and reported. No held-out evaluation has been performed.
- Limitations: synthetic public dataset; no independent human annotation review; shared reasoning patterns with development cases; existing loader is development-only; no held-out evaluation performed. Results from this set must not be represented as measured until an approved evaluation is run.
- No verifier, benchmark, or full test suite was run for this freeze.
