# ADR 0001: Start with a modular monolith and local-first adapters

**Status:** Accepted  
**Date:** 2026-12-01

## Context

DeepInvestigator must eventually coordinate document retrieval, vision analysis,
LLM calls, mission state, and evidence-backed reports. The project is a solo
portfolio project, so early choices must maximize reproducibility, testability,
and demonstrable engineering value without creating operational overhead.

Cloud services and hosted model providers introduce credentials, cost, latency,
and failure modes that would make the earliest milestones harder to run and
evaluate. Splitting the system into microservices before workloads are known
would add deployment and interface maintenance without evidence that isolation
is necessary.

## Decision

Build one Python application organized into domain-focused modules. Keep domain
logic behind typed interfaces so storage, LLM, and vision implementations can
be exchanged without coupling the workflow to a cloud provider or framework.

The default development path is local:

- tests use deterministic mocks for external providers;
- local storage and local adapters are supported before AWS services;
- cloud deployment is deferred until local evaluation shows a concrete need;
- every external tool call will have explicit schemas, permissions, timeouts,
  and bounded retries.

Long-running or GPU-heavy vision work may move to a worker only after measured
resource or latency needs justify that split.

## Consequences

This keeps the first milestones easy to run from a fresh clone and makes unit
and integration tests inexpensive. It also provides a credible path to later
adapters such as Ollama/Bedrock and local filesystem/S3 without rewriting the
domain workflow.

The trade-off is that a single process is not the final scaling architecture.
If measurements show that vision workloads impair API responsiveness, mission
execution and vision work can be separated behind the existing interfaces.

