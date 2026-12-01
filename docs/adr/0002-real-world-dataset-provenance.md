# ADR 0002: Acquire real visual evidence through a controlled local adapter

## Status

Accepted on 2026-12-01.

## Context

The project needs real industrial visual evidence without representing benchmark
images as observations from its fictional factory. MVTec AD is a suitable initial
source: it contains industrial anomaly images, official train/test structure, and
pixel-level anomaly annotations. The proposed initial categories are `bottle`,
`cable`, and `metal_nut`, which map only to the fictional lines L-A, L-B, and L-C.

The official dataset page states that MVTec AD is licensed under CC BY-NC-SA 4.0.
The MVTec download centre currently requires an MVLogin. Raw assets must not be
committed, redistributed, used in a public demo, or uploaded to cloud storage
without a separate licence review.

## Decision

- Keep raw, processed, and generated dataset artifacts out of Git.
- Version the source registry, a data card, and the configuration that records the
  synthetic line-to-category mapping.
- Require a person to obtain MVTec AD through the official route and explicitly
  acknowledge the licence before the local manifest script scans it.
- Create opaque asset IDs and SHA-256 hashes locally. Store original relative paths
  and defect labels only in an ignored `*.private.json` provenance manifest.
- Preserve official train/test split labels. Never expose defect labels or masks to
  agent-facing tools.
- Keep the synthetic factory records clearly marked as fictional associations; no
  report may treat an MVTec image as evidence from the fictional factory.

## Consequences

This provides a reproducible path to real visual assets while keeping an offline
test suite and respecting source access controls. It does not yet implement image
inference, factory generation, or a public-data benchmark; those remain later
milestone work.
