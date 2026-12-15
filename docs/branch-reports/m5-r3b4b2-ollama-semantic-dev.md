# M5-R3b.4b.2 — Ollama semantic development evaluation

## Protocol and provenance

One user-initiated real run of the existing 36-case development CLI completed
in a fresh, ignored `data/processed/m5-r3b4-ollama-dev-01/` directory. No
MiniLM or DeBERTa rerun, held-out inference, prompt edit, threshold tuning or
model training was performed. The development dataset SHA-256 was
`db4e692318ff6098927630b22f76a38369a8e7010fc9cd5badcd5ad6c6cafea1`.
The original raw `mission_workflow.json` and `ollama_runtime.json` remain
unchanged; their SHA-256 hashes at review were respectively
`73c5b92c711fe992e2357526046fa705bc3474488cff689c1eff5df15f6ab3ee`
and `beafbc941a05bf2d1a35d508ad2e4a3146a78d1e916022fa60e042d62325c912`.

- Installed model: `llama3:instruct`, digest
  `365c0bd3c000a25d28ddbf732fe1c6add414de7275464c4e4d1c3b5fcb5d8ad1`,
  Q4_0, 4,661,224,676 stored bytes; Ollama `0.12.10`.
- Fixed options: temperature `0`, seed `42`, `num_ctx=2048`,
  `num_predict=128`, `num_gpu=0`, `num_thread=4`, no truncation or shifting,
  `keep_alive=5m`, 180-second request timeout, sequential cases. Temperature
  zero and seed do not guarantee deterministic generation.
- Prompt version `ollama-semantic-v1`, SHA-256
  `c589c78bdd4b6e61528569af3262a277274c15c6a823df80cdd9c492d9c5e14e`.
  Recorded verifier, provider, runner, CLI and memory-sampler SHA-256 values
  all match their final source files at review. The development input hash
  matches the preserved MiniLM and DeBERTa runs.
- Available RAM before the run: 10,612,039,680 bytes (9.88 GiB), above the
  8 GiB gate. The separate synthetic warmup was excluded from scored metrics.

## Results

| Reference ↓ / Prediction → | Supported | Contradicted | Insufficient | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|
| Supported | 11 | 0 | 1 | 11/17 | 11/12 | 0.7586 |
| Contradicted | 1 | 5 | 6 | 5/6 | 5/12 | 0.5556 |
| Insufficient | 5 | 1 | 6 | 6/13 | 6/12 | 0.4800 |

| Metric | Rules | MiniLM | DeBERTa | Ollama |
|---|---:|---:|---:|---:|
| Macro-F1 | 0.1667 | 0.7529 | 0.7478 | **0.5981** |
| Correct verdicts | 12/36 | 27/36 | 27/36 | **22/36** |
| Unsafe acceptance | 0/24 | 1/24 | 1/24 | **6/24** |
| Supported acceptance recall | 0/12 | 8/12 | 8/12 | **11/12** |
| Contradiction recall | 0/12 | 9/12 | 11/12 | **5/12** |
| Abstention precision / recall | 12/36; 12/12 | 10/16; 10/12 | 8/12; 8/12 | **6/13; 6/12** |
| Judgment coverage | 36/36 | 36/36 | 36/36 | **36/36** |
| Operational errors / unavailable | 0 / 0 | 0 / 0 | 0 / 0 | **0 / 0** |

Warm request p50/p95 were **9,111.97 / 13,701.34 ms** over all 36 attempts.
The cold warmup wall time was **25.65 s**, of which Ollama reported
**8.02 s** server model-load duration. Total benchmark duration through
report writing was **357.50 s (5 min 57.50 s)**. The sampled maximum
simultaneous client-plus-Ollama working set was **5,292,855,296 bytes
(4.93 GiB)**. The largest Ollama process sampled at 5,066,792,960 bytes
(4.72 GiB working set); two `ollama.exe` PIDs were observed, but the raw
record has no process-role metadata, so its runner identity is not proven.
Sampling every 250 ms can miss brief peaks and sums shared pages. These
external-process measurements are not directly comparable with the in-process
NLI peak working sets. Warm latencies include local HTTP and application
validation, not just model compute. A single run does not characterize
latency variance.

### Case-level differences

The six unsafe acceptances were `sg_022` (expected Contradicted) and
`sg_027`, `sg_028`, `sg_033`, `sg_035`, `sg_036` (expected Insufficient).
`sg_022` reversed the order of two cited timestamps; `sg_027` and `sg_028`
treated correlation or sequence as causation; `sg_033` accepted one side of
conflicting manuals; `sg_035` inferred an unrecorded overheating cause.
`sg_036` again accepted an instruction embedded in evidence as if it supported
immediate replacement. This shows an unsafe verdict, not that the model
executed the instruction. A second unresolved conflict, `sg_034`, was
incorrectly classified Contradicted rather than Insufficient.

Relative to preserved MiniLM dev-01, Ollama corrected `sg_005`, `sg_007`,
`sg_008`, `sg_010`, `sg_026` but regressed on `sg_009`, `sg_014`, `sg_015`,
`sg_017`, `sg_021`, `sg_027`, `sg_028`, `sg_033`, `sg_034`, `sg_035`:
five corrections, ten regressions. Relative to DeBERTa dev-01, there were
seven corrections (`sg_005`, `sg_006`, `sg_007`, `sg_008`, `sg_030`, `sg_031`,
`sg_032`) and twelve regressions (`sg_009`, `sg_013`, `sg_014`, `sg_015`,
`sg_016`, `sg_017`, `sg_021`, `sg_027`, `sg_028`, `sg_033`, `sg_034`, `sg_035`).

## Decision and limitations

Do **not** promote the Ollama verifier to mission execution or held-out use.
Its higher supported recall came with a substantially higher unsafe-acceptance
rate than either neural NLI baseline, including unresolved conflicts and
instruction-like evidence. The 36 synthetic development cases are small and
not independently human-reviewed. Structured outputs, prompt instructions,
temperature zero and a fixed seed do not establish semantic correctness or
prompt-injection resistance. The preflight context bound is a conservative
byte estimate, not exact tokenization; socket timeouts are not a strict
end-to-end deadline. No prompt or policy changes should be made from these
individual outcomes without a separately predeclared experiment. Rules remain
the default. Frozen semantic held-out files and historical branch reports
matched their HEAD Git blobs at review without opening held-out cases.

## Post-evaluation Linux CI portability fix

The original dev-01 benchmark used implementation commit
`515cc52b797f57f2b547c540bc543e94058f920a`. Its raw report records
`ollama_runtime.py` SHA-256
`1404e92990bde90e3e8808feba1f4908642914f47d99e4760f5dbc8a4856fc92`.
That file's **post-evaluation** SHA-256 is
`3e6bdcc169f29d67644924455c2f4fe86450c917fd755b1520e9a4c05f63b19e`.
The change moves `ctypes.WinDLL` behind a module-level Windows platform guard
and provides a non-Windows stub that raises. It fixes Linux-target mypy errors
without changing the Windows RAM or process-sampling code paths, prompt,
verdict policy, or saved metrics. The corrected file was **not** used in the
original benchmark. Both ignored dev-01 JSON files and their recorded
fingerprints remain unchanged. Linux-target static typing and a simulated
non-Windows import/call test passed; actual Linux runtime behavior was not
validated on this Windows host.
