# Local visual language backend — experimental decision

Status: R6b implementation and limited evaluation closed; not production-ready.
See [audited results and limitations](../branch-reports/m5-r6b-vlm-closure.md).

```mermaid
flowchart LR
  A[Authorized opaque asset resolver] --> B[Bounded metadata-free RGB decoding]
  B --> C[Typed VisualLanguageModel port]
  C --> D[Local-only spawned CPU worker]
  D --> E[Strict output validation]
  E --> F[Private experimental observations and provenance]
  B --> G[Separate specialized anomaly detector]
```

The VLM receives pixels and a fixed task, not paths, labels, masks, category/defect metadata
or PatchCore scores. Trusted application-generated provenance is separate from model JSON.
Explicit pinned local safetensors, lazy optional imports, offline loading, bounded tokens,
sequential IPC and resource/deadline gates keep the default application lightweight.
Only a completely received, healthy, correlated invalid-output reply is recoverable;
fatal worker/IPC/resource errors terminate and fail closed. No retries, repair or fallback.

**Decisions:** retain the interchangeable port; retain PatchCore as the selected experimental
industrial anomaly detector; keep SmolVLM2-500M opt-in for observation experiments only.
Do not register it as a production mission/API tool or promote its outputs to trusted visual
evidence. Experimental evidence IDs identify executions, not proof of factual support.
Existing default image-inspection behavior remains unchanged.

The frozen evaluation achieved 23/30 accepted results and attempted all 30 requests, but
anomaly recall was zero on 12 decided anomalies. All accepted outputs reproduced the
prompt example, with duplicates in nine responses. Human semantics were not evaluated.
Operational recovery is not improved visual reasoning. Future work requires separately
designed evidence of grounded observations and a fresh evaluation, not test-set tuning
or promotion based on syntactically valid output. No automatic new-model selection.
