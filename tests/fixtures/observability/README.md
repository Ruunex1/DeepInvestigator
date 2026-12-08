# Synthetic observability fixture

`synthetic_metrics.jsonl` contains 50 synthetic JSON objects, one per line,
with a fixed UTC timestamp. Lines 1–22 retain the original regression
population; later lines expand scenario coverage. Identifiers are invented.
Records carrying `fixture_case: negative_*` intentionally violate or omit
expected measurements or categories; they are not valid production examples.

| Lines | Coverage |
| --- | --- |
| 1–7, 23–27 | Numeric HTTP responses; matched, unmatched and repeated-ID null statuses; missing/invalid status. |
| 8–12, 28–29, 31 | Domain and persistence outcomes, legacy and unknown statuses, budget exhaustion. |
| 13–15, 30, 32–34 | Mock, Bedrock, Ollama, retry and restarted attempt numbers, unknown categories, zero/missing/invalid and inconsistent token measurements. Line 30 shares a synthetic mission ID with line 31. |
| 16–17, 35–37 | Tool success/failure, known/unknown categories and zero/missing/invalid durations. |
| 18–19, 38–40 | Repeated reported chunks, success/failure and zero/missing chunks. |
| 20–21, 41–43 | Retrieval success/failure, zero/missing results and result count above top-k. |
| 22, 44–50 | Complete/zero citation counters, missing fields, missing or invalid retained, removed above checked and a violated invariant. |

## Independent expected-result arithmetic

`expected_metrics.json` is hand-counted from the fixed records, not generated
from the aggregator. It is an independently calculated **selected-field** oracle;
the acceptance test checks its nested fields but does not yet compare every
output field. The values describe synthetic observations, not live performance.

- HTTP: 4 numeric statuses, including 2 errors; 4 null completions include
  one uniquely matched exception. Thus numeric error rate is 2/4, while the
  observed confirmed-failure proportion is (2+1)/10. Five durations are
  0, 10, 20, 30, 40 ms: mean and p50 are 20; linear p95 is 38.
- Missions: 3 completed out of 7 recognized domain outcomes; persistence is
  3 successes out of 5 known outcomes; one of five jointly eligible records is
  completed with successful persistence. Two durations 100 and 200 ms have
  mean/p50 150 and p95 195.
- LLM: 5 successes and 2 failures among 7 attempts, with one observed retry.
  Four recognized non-Mock attempts have three known input, output and total
  samples: sums 2, 7 and 10; the last includes one inconsistent total. Two
  known inference samples are both zero. Other/unknown provider and Mock
  values are excluded from recognized non-Mock usage.
- Tools: 2 successes, 3 failures; valid durations 0, 2 and 4 ms have mean/p50
  2 and p95 3.8. Ingestion reports 3+3+0 = 6 chunks across three valid samples
  among four successful operations; repeated records are not deduplicated.
- Retrieval: 4 successes and one failure; returned counts 1, 0 and 2 are three
  known values, so zero-result rate is 1/3 and one exceeds requested top-k.
- Citation: three consistent checked/removed pairs are (3,1), (0,0), (2,1):
  the ratio is (1+0+1)/(3+0+2) = 2/5. Three pairs are missing/invalid and two
  inconsistent. Observed checked and removed sums include all individually
  valid successful-event measurements, not only the consistent pairs.

These are not a production benchmark. The accepted selected-field oracle covers
178 of 707 aggregate leaf paths; 529 paths remain independently unverified.
