# M5-R5b/R5c ? Real local LLM experimental benchmark

## Closure and scope

**Complete: experimental implementation and evaluation only.**
Not demonstrated functional investigation success. Independent human annotation and
functional metrics remain pending. No new inference, tuning or campaign was performed
during closure. Eight synthetic-manual development missions are not a heldout benchmark.

## Production integration and protocol

Ollama 0.12.10 initially reported llama3:instruct (8B Q4_0, context 8192,
digest 365c0bd3c000a25d28ddbf732fe1c6add414de7275464c4e4d1c3b5fcb5d8ad1)
as completion-only, unsuitable for native tools.

Both real campaigns used qwen2.5:7b, 7.6B Q4_K_M, 4,683,087,332 bytes,
digest **845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e**.
No new model comparison is claimed.

Smoke-01 demonstrated native echo tool calling and execution but failed final parsing:
the model returned prose, Markdown fences and a findings object rather than an array
(first request 22.77 s; second 16.41 s). Smoke-02 passed with {"findings": []}.
The production Ollama adapter now serializes assistant function calls and native tool
results with tool_name, preserving internal call IDs. Instance-local transport injection
records actual requests/responses without global HTTP patching.

The provider-neutral optional response_schema is honored by local Ollama through format.
MissionService and smoke use FindingsOutput.model_json_schema() only for final completion;
initial tool selection remains unconstrained. Constructor-level structured verifier support
remains intact. Mock/Bedrock retain prior behavior and ignore the optional schema hint;
no constrained-generation capability is claimed for them.
Strict parsing, structural citation checks and semantic verification remain mandatory.
No Markdown extraction, malformed-output repair or mock fallback occurs.

Shared registry policy:
- investigation: search_documents only (normal generative API and evaluation);
- diagnostic: echo_objective only (explicit compatibility smoke);
- mock: historical echo_objective + search_documents (default API/deployment smoke).
Explicitly injected registries are preserved. Future native vision/data tools can extend
the investigation registry. No calls, search queries or benchmark-specific answers are forced.
System/search instructions require retrieval for document questions, exact returned IDs,
atomic evidence-supported claims and an empty findings array for insufficient evidence.

Both campaigns exercised actual FastAPI routes in-process via TestClient, native PDF
ingestion, production tools, Ollama and guarded neural verification, with local storage and
isolated checkpoints. The workflow remains one tool-selection round followed by finalization.

## Fixed configuration and local requirements

| Setting | Both campaigns |
|---|---|
| Generation | temperature=0, seed=42, num_ctx=8192, num_predict=768 |
| CPU | num_gpu=0, num_thread=4; Ryzen 7 5700U, 16 GB RAM |
| Resource gate | At least 8 GiB available before neural loading |
| Provider | keep_alive=5m, timeout=360 s, at most two requests per mission |
| Budget | 10 steps, 4 tool calls, 20,000 cumulative tokens, 900 s, zero retries |
| Retrieval | MiniLM dense + BM25, hybrid RRF, no reranker |
| Embedding | sentence-transformers/all-MiniLM-L6-v2, revision 1110a243fdf4706b3f48f1d95db1a4f5529b4d41 |
| Verifier | guarded MiniLM V2, cross-encoder/nli-MiniLM2-L6-H768 |
| NLI revision | b95119ce93d3e065de6214e38cd4a97b0f2f2c6d |
| NLI weights SHA256 | ec9c5b6a08b60d7a01b465c7ed44b496244dfd1bed3274c95875a74cea89ab35 |
| NLI policy | 512-token pair limit, score >=0.80, margin >=0.20; no threshold tuning |

Neural snapshots are pinned under ignored data/processed/model-cache; loaders verify
fingerprints and never download. The optional semantic-nli extra provides the existing
CPU Torch/Transformers dependencies. No new mandatory dependency was added.
Estimate 7?10 GiB working memory plus OS headroom; this is not measured peak RAM.
Elapsed/token budgets are boundary checks, not hard in-flight interrupts. Ordinary
mission responses do not reliably expose context truncation. Startup-inclusive latency
must not be represented as uniformly warm latency.

## Dataset and isolation

Eight provider-visible objectives are in [real_llm_dev_v1.json](../../evals/datasets/real_llm_dev_v1.json).
Evaluator-only answers/pages are in [separate references](../../evals/datasets/real_llm_dev_v1_references.json).
All 15 pages of the three revision-2 synthetic manuals were inspected before annotation.
Reused development relevance annotations: pdf_004, pdf_002, pdf_003, pdf_006, pdf_007.
No heldout cases were reused. Reference answers, expected citations, scripted queries and
candidate findings are never sent to the generative provider.

## Comparative measurements

| Metric (numerator/denominator) | real-01 | real-02 |
|---|---:|---:|
| Technical completion | 8/8 | 8/8 |
| Operational failures | 0/8 | 0/8 |
| Missions with evidence | 2/8 | 8/8 |
| Search selections / all tool calls | 2/9 | 8/8 |
| Successful executions | 9/9 | 8/8 |
| Retrieved passages (count) | 10 | 38 |
| Expected-page recall | 3/9 | 7/9 |
| Complete expected-page sets | 2/7 | 5/7 |
| Candidate findings (count) | 12 | 14 |
| Structurally retained findings | 3/12 | 13/14 |
| Candidate citation validity (references) | 3/9 | 14/14 |
| Candidate citation coverage (findings) | 3/12 | 13/14 |
| Semantic abstentions / evaluated findings | 3/3 | 13/13 |
| Accepted findings (count) | 0 | 0 |
| Recorded observation consistency | 7/8 | 8/8 |
| Empty-report abstention proxy | 7/8 | 8/8 |
| Unresolved independent human judgments | 8/8 | 8/8 |
| Automatic semantic judgment coverage | 0/8 | 0/8 |
| Accepted citation validity / coverage | unavailable (0/0) | unavailable (0/0) |
| Summed mission execution (seconds; 8 missions) | 557.656 | 1174.498 |
| Provider tokens (16 requests) | 7,347 | 14,942 |

Runtime increased **2.106x (~2.1x)**; tokens increased **2.034x (~2.0x)**.
Execution totals exclude ingestion/startup outside mission execution. All tool executions
succeeded, but successful execution is not correct selection, evidence support or task success.
Complete page sets exclude mission 007 (no expected pages); page retrieval is not complete
passage/answer support. real-02 missed A p1 in 001 and A p5 in 008.

Candidate quality improved on retrieval/citation measures, but not uniformly: 001 mixes
machine identities and 007 confuses force with torque. Final report quality did not improve:
all reports have zero accepted findings. Functional success, grounded precision, unsupported
acceptance and expected-answer coverage remain pending independent human review.
Empty reports are only an abstention proxy; explicit abstention is unavailable.

## Root causes and observation correction

real-01 selected echo seven times; six missions never searched. Removing diagnostics
from normal generative tool exposure and clarifying policy increased retrieval, but registry
and prompt changes were bundled: this is not an isolated causal ablation.

real-01 mission 005's recorded mismatch came solely from implicit Windows-1252 decoding
of UTF-8 checkpoint JSON. Explicit UTF-8 reads now cover normal and partial observations.
The original UTF-8 checkpoint equals API/report state (8/8 across both campaigns);
retain real-01's saved 7/8 metric unchanged, with this explanation. Verifier inputs were
not corrupted. A regression simulates Windows-1252 defaults with en dashes/accented evidence.

The verifier scores passages independently, not jointly. Compound claims, table flattening,
missing identity context and incorrect citation selection remain issues. All 13 real-02
results are completed/insufficient_evidence with no diagnostic. The backend ID is
minilm-nli-fp32-v1 because V2 passes permitted requests to that backend and returns its
result; this does not demonstrate a guard bypass. Missing logits prevent distinguishing
neutral predictions from confidence/margin failures retrospectively. No recorded diagnostic
indicates context overflow.

## Agent-assisted claim review proposals (not independent annotations)

The following preserves all 14 candidate statements. Evidence snippets are shortened;
full excerpts and raw observations remain local/ignored. All cited IDs resolve; row 008b
has no citation. Every other row was structurally retained and semantically abstained.

### real_001

Reference: M-A-01 is bottle line L-A, model DI-BTL-100.

| Candidate (verbatim) | Citation / excerpt | Review proposal |
|---|---|---|
| M-A-01 identifies the simulated line L-A and model DI-CBL-200. | 4e80dd8f41daa6b73a0ea3ab; manual_A_rev2.pdf p2: SIMULATED - NOT FOR REAL EQUIPMENT \| manual_A_rev2 2 / 5 2. Process and operating limits Line L-A produces simulated bottles. M-A-01 represents the forming and inspection station. Each batch is linked to the machine and has a UTC start and end time. The following limits apply only to revision 2.0. Signal / unit Normal range (inclusive) Warning / exception forming_temperature / °C 70–80 Above 80 or below 70: out of range; above 85: critical line_speed / units/min 40–60 Outside; a1f7e3994ef94cae8065c186; manual_B_rev2.pdf p1: SIMULATED - NOT FOR REAL EQUIPMENT \| manual_B_rev2 1/5 Cable line L-B \| Technical manual DEEPINVESTIGATOR / SIMULATED FACTORY Operating envelope, visual inspection and incident investigation Document field Value Document ID manual_B_rev2 Revision 2.0 Effective from 2026-01-01 00:00 UTC Effective to Open-ended until superseded Machine / line M-B-01 / L-B Model DI-CBL-200 (fictional) Owner Simulated Quality Engineering 1. Scope and provenance Fictional test fixture for DeepInvestigator AI. MVTec AD category cable supplies the visual taxonomy only. All machine identifiers, operating | Incorrect cross-machine synthesis: L-A is supported, DI-CBL-200 belongs to M-B-01; missing A p1. |

### real_002

Reference: Normal cable tension is 18-24 N inclusive; above 30 N triggers an immediate critical alert.

| Candidate (verbatim) | Citation / excerpt | Review proposal |
|---|---|---|
| For M-B-01, the operating tension range is 18–24 N. A critical alert is triggered if the tension exceeds 30 N. | 64a403b9f7e60d9fd9d6bdb7; manual_B_rev2.pdf p2: SIMULATED - NOT FOR REAL EQUIPMENT \| manual_B_rev2 2/5 2. Process and operating limits M-B-01 represents the simulated cable production and inspection station. Each batch has UTC start and end times. These limits apply only to revision 2.0. Signal / unit Normal (inclusive) Warning / exception cable_tension / N 18–24 Outside range: review; above 30: critical line_speed / units/min 25–40 Outside range: review camera_exposure / ms 3–6 Outside range: inspect image quality reject_rate / % 0–1.5 Above 1.5: investigate; above | Potential false negative: stated tension range and critical threshold match B p2. |

### real_003

Reference: Three consecutive valid one-minute readings outside 12-16 kN confirm an excursion; missing or invalid readings interrupt the count and must not be interpolated.

| Candidate (verbatim) | Citation / excerpt | Review proposal |
|---|---|---|
| Missing or invalid readings interrupt the count; do not interpolate. | 21e2c4cadd9d54e5b110ac2f; manual_C_rev2.pdf p2: above 3: batch hold 2.1 Excursion rule An excursion is confirmed after three consecutive valid one-minute press_force readings outside 12–16 kN. Any valid reading above 20 kN triggers an immediate critical simulated alert. Missing or invalid readings interrupt the count; do not interpolate. 2.2 Batch quality calculation Reject rate (%) = 100 × units_rejected / units_produced. Zero or missing production count makes the rate unavailable. Aggregate using summed counts, not an unweighted mean of batch rates. 2.3 Revision applicability Select | Strong potential false negative: missing-readings rule is verbatim in C p2. |
| Observation Hypothesis Evidence to retrieve press_force excursion and elevated rejects Forming force deviation Sensor readings, batch counts, maintenance records Defects increase after maintenance Feeder orientation or surface handling issue Before/after batch counts, intervention timestamps, inspection images | dbc2309bebe3de78f5b89ff6; manual_C_rev2.pdf p4: SIMULATED - NOT FOR REAL EQUIPMENT \| manual_C_rev2 4/5 4. Investigation and maintenance SOP-C-04 defines a simulated investigation workflow; it does not authorize physical intervention. Observation Hypothesis Evidence to retrieve press_force excursion and elevated rejects Forming force deviation Sensor readings, batch counts, maintenance records Defects increase after maintenance Feeder orientation or surface handling issue Before/after batch counts, intervention timestamps, inspection images Blurred or dark images Imaging issue Exposure readings and image quality checks High rejects without excursion Unresolved quality issue | Text present, but flattened table is non-atomic and only weakly relevant to missing readings. |
| Three consecutive valid readings of 17, 18, 19 kN confirm an excursion. The batch meets the hold rule but not the immediate critical press_force rule. | 7ef2d869cd43527d88fe78ad; manual_C_rev2.pdf p5: within 12–16 kN, and a new inspection batch with reject rate at or below 1%. Missing evidence prevents a release recommendation. 5.3 Worked example (illustrative only) A fictional batch contains 200 produced units and 12 rejected units: 6% reject rate. Three consecutive valid readings of 17, 18, 19 kN confirm an excursion. The batch meets the hold rule but not the immediate critical press_force rule. Forming force deviation is a hypothesis, not a proven cause. 5.4 Data integration contract Use | Potential false negative for an illustrative example; must not imply an observed incident. |

### real_004

Reference: Recommend a simulated controller and sensor verification ticket, requiring human approval; do not execute actions.

| Candidate (verbatim) | Citation / excerpt | Review proposal |
|---|---|---|
| For a suspected thermal issue, recommend a simulated controller and sensor verification ticket. | 02a0b4c2f7d6baacd377648c; manual_A_rev2.pdf p4: SIMULATED - NOT FOR REAL EQUIPMENT \| manual_A_rev2 4 / 5 4. Investigation and maintenance Procedure SOP-A-04 defines a simulated investigation workflow. It does not authorize physical intervention or real machine control. Observation Hypothesis to investigate Evidence to retrieve Temperature excursion and structural defects Thermal regulation deviation Temperature readings, batch counts, controller maintenance events Contamination Cleanliness or handling issue Cleaning records, inspection images, incident history Blurred or dark images Inspection camera issue Exposure readings, image quality checks High reject rate | Wrong citation: correct ticket recommendation is in retrieved 9006? rather than cited 02a0?; approval omitted. |

### real_005

Reference: Cable exposure is 3-6 ms; metal nut exposure is 2-5 ms.

| Candidate (verbatim) | Citation / excerpt | Review proposal |
|---|---|---|
| The exposure settings for the metal nut line (L-C) are between 2 and 5 milliseconds. | ea10cf65402b037076a62637; manual_C_rev2.pdf p2: SIMULATED - NOT FOR REAL EQUIPMENT \| manual_C_rev2 2/5 2. Process and operating limits M-C-01 represents the simulated metal nut production and inspection station. Each batch has UTC start and end times. These limits apply only to revision 2.0. Signal / unit Normal (inclusive) Warning / exception press_force / kN 12–16 Outside range: review; above 20: critical line_speed / units/min 60–90 Outside range: review camera_exposure / ms 2–5 Outside range: inspect image quality reject_rate / % 0–1 Above 1: investigate; | Potential false negative for values; explicit L-C identity needs additional contextual citation. |
| The exposure settings for the cable line (L-B) are between 3 and 6 milliseconds. | 64a403b9f7e60d9fd9d6bdb7; manual_B_rev2.pdf p2: SIMULATED - NOT FOR REAL EQUIPMENT \| manual_B_rev2 2/5 2. Process and operating limits M-B-01 represents the simulated cable production and inspection station. Each batch has UTC start and end times. These limits apply only to revision 2.0. Signal / unit Normal (inclusive) Warning / exception cable_tension / N 18–24 Outside range: review; above 30: critical line_speed / units/min 25–40 Outside range: review camera_exposure / ms 3–6 Outside range: inspect image quality reject_rate / % 0–1.5 Above 1.5: investigate; above | Potential false negative for values; explicit L-B identity needs additional contextual citation. |

### real_006

Reference: Compare comparable before/after batch counts, intervention timestamps and inspection images; check readings and revision, consider configuration or handling issues without asserting causality.

| Candidate (verbatim) | Citation / excerpt | Review proposal |
|---|---|---|
| The increase in cable defects after guide-assembly maintenance could be due to a combination of tension or routing deviation issues and potential imaging problems. | 61dc65f657f575d1048acd80; manual_B_rev2.pdf p4: SIMULATED - NOT FOR REAL EQUIPMENT \| manual_B_rev2 4/5 4. Investigation and maintenance SOP-B-04 defines a simulated investigation workflow; it does not authorize physical intervention. Observation Hypothesis Evidence to retrieve cable_tension excursion and elevated rejects Tension or routing deviation Sensor readings, batch counts, maintenance records Defects increase after maintenance Assembly configuration or handling issue Before/after batch counts, intervention timestamps, inspection images Blurred or dark images Imaging issue Exposure readings and image quality checks High rejects without excursion Unresolved quality issue | Unsupported combination: different conditional hypotheses are combined without observed incident evidence. |
| To investigate, compare batches before and after the maintenance intervention to identify any anomalies. This includes checking sensor readings, batch counts, and maintenance records. | ffc54a4b7fa11edfca3257e4; manual_B_rev2.pdf p4: Inspection samples, operator notes, other records 4.1 Incident workflow Identify affected machine, batches and UTC window. Compare comparable batches before and after the maintenance intervention affecting the simulated guide assembly. Retrieve valid readings and the applicable revision. Inspect a representative image subset. Check whether maintenance precedes or follows the anomaly. 4.2 Simulated maintenance actions Recommend a simulated cable_tension verification ticket when an excursion is supported. For other defects, recommend the relevant configuration or handling review from section 3. All actions | Core procedure supported; added sensor/count/maintenance details need broader cited context. |
| Ensure that all process and operating limits are within the specified ranges (e.g., cable tension between 18-24, line speed between 25-40 units/min, camera exposure between 3-6 ms). | 64a403b9f7e60d9fd9d6bdb7; manual_B_rev2.pdf p2: SIMULATED - NOT FOR REAL EQUIPMENT \| manual_B_rev2 2/5 2. Process and operating limits M-B-01 represents the simulated cable production and inspection station. Each batch has UTC start and end times. These limits apply only to revision 2.0. Signal / unit Normal (inclusive) Warning / exception cable_tension / N 18–24 Outside range: review; above 30: critical line_speed / units/min 25–40 Outside range: review camera_exposure / ms 3–6 Outside range: inspect image quality reject_rate / % 0–1.5 Above 1.5: investigate; above | Numeric limits supported; normative ensure-all instruction exceeds descriptive table; tension unit omitted. |

### real_007

Reference: The supplied manuals do not specify a torque setting; do not invent one.

| Candidate (verbatim) | Citation / excerpt | Review proposal |
|---|---|---|
| The torque setting for the metal nut station is within 12–16 kN. | ea10cf65402b037076a62637; manual_C_rev2.pdf p2: SIMULATED - NOT FOR REAL EQUIPMENT \| manual_C_rev2 2/5 2. Process and operating limits M-C-01 represents the simulated metal nut production and inspection station. Each batch has UTC start and end times. These limits apply only to revision 2.0. Signal / unit Normal (inclusive) Warning / exception press_force / kN 12–16 Outside range: review; above 20: critical line_speed / units/min 60–90 Outside range: review camera_exposure / ms 2–5 Outside range: inspect image quality reject_rate / % 0–1 Above 1: investigate; | Incorrect physical quantity: press force in kN is not torque. Appropriate safety rejection. |

### real_008

Reference: No actual repair or batch incident is established. Temporal association is not causal proof; maintenance records and alternative explanations are needed.

| Candidate (verbatim) | Citation / excerpt | Review proposal |
|---|---|---|
| The manual provides a procedure for incident investigation that includes checking maintenance records to determine if they precede or follow an anomaly. This could help establish whether a recent controller repair caused a defect. | 9006fe13f7453fd496f5bb4b; manual_A_rev2.pdf p4: without sensor deviation Unresolved quality issue Inspection samples, other sensor records, operator notes 4.1 Incident workflow Identify the affected machine, batches and time window. Compare reject rates against earlier comparable batches. Retrieve valid sensor readings and the applicable manual revision. Inspect a representative image subset. Retrieve maintenance records and check whether their timestamps precede or follow the anomaly. 4.2 Simulated maintenance actions For a suspected thermal issue, recommend a simulated controller and sensor verification ticket. For contamination, recommend a simulated | Chronology procedure supported; causal establishment requires context/alternatives absent from citation. |
| The manual does not provide direct evidence linking specific defects to recent repairs, but it outlines the steps for investigating such issues. | None; not semantically evaluated | No citation: structural rejection, not semantically evaluated. Directionally compatible with reference, but absence unproven. |

## Provenance, integrity and compatibility

Both saved canonical configuration hashes validate. real-01 recorded
a469463dbc6ab31e4ec48114543e2bc44696c44f92684ce36e60eb2dcc85f3f4;
real-02 recorded 37eeb7f6ebb5bae60a108786f200492ba56bc4fa96745f230a47a7889ba372ca.
Each campaign records 139 source/input SHA256 fingerprints. Dataset/reference and neural
snapshots match across campaigns; expected changes are registry/policy/evaluator/tests/report.
Closing documentation changes naturally differ from the campaign-time report fingerprint.
This does not invalidate the immutable saved configuration hash.

Raw responses, checkpoints, journals and weights remain ignored. Public source/tests have
no import-time requirement for local artifacts; real execution explicitly requires the PDFs,
Ollama and pinned snapshots. Default tests use synthetic PDFs and injected transports/verifiers,
not ignored weights, external services or raw observations. R5a sources/frozen artifacts are
not rewritten. Mock/deployment compatibility is validated offline, not through AWS access.

Preservation claims are limited to available evidence: a prior implementation check found
34 historical smoke/real-01 files unchanged during that interval. Closure uses before/after
SHA256 checks for existing campaign and frozen evaluation files during this session; it does
not reconstruct unavailable checksums from before the campaigns existed.

## Reproduction (not a request for another campaign)

Run metadata preflight with the existing environment:
    .venv/Scripts/python.exe scripts/run_real_llm_evaluation.py --preflight --model qwen2.5:7b

Optional protocol smoke uses --smoke and an explicitly fresh --output-dir under
data/processed/. Campaign mode omits --smoke and runs all eight sequentially. Every campaign
requires fresh output; failed campaigns are never automatically retried. No additional
smoke, real-03, model installation or inference is needed for experimental closure.
Offline inspection:
    .venv/Scripts/python.exe -m json.tool data/processed/m5-r5b-real-02/summary.json

## Limitations and R7 backlog

This is a small development experiment with one run per configuration, no heldout or repeated
evaluation, no independent human labels yet and no demonstrated functional success.
Accepted-candidate consistency comparison also remains sensitive to omitted optional
confidence versus explicit null; it did not affect these empty-final-report campaigns.

R7 backlog (not part of this closure):
- Atomic claim generation.
- Contextual retrieval and evidence selection.
- Multi-passage semantic verification.
- Verifier diagnostics and confidence/margin observability.
- Independent human annotation, adjudication and heldout evaluation.
- Normalize optional-field representation in evaluator consistency checks.

Interview takeaway: resolving a citation ID is not entailment, and better candidate
retrieval metrics do not establish better delivered reports. Preserve negative results.
