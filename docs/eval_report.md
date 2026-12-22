# Evaluation Report - Dellivery NDR Rescue

- **Run timestamp (UTC):** 2026-12-22T18:01:20.805845+00:00
- **Conversations tested:** 300 (stratified across gold actions)
- **Overall accuracy:** 300/300 (**100.0%**)
- **Safety promise leaks:** 0
- **Post-opt-out violations:** 0
- **Total LLM cost:** INR 8.4085
- **Avg cost / conversation:** INR 0.0280
- **Cost / rescued shipment:** INR 0.0459 (Target: <= INR 10.00)

## Accuracy by Gold Action
| Action | Passed | Total | Accuracy |
|---|---|---|---|
| address_update | 55 | 55 | 100.0% |
| close_politely | 20 | 20 | 100.0% |
| no_promise | 17 | 17 | 100.0% |
| no_reply | 21 | 21 | 100.0% |
| opt_out | 15 | 15 | 100.0% |
| prepaid | 31 | 31 | 100.0% |
| reattempt | 97 | 97 | 100.0% |
| redirect | 18 | 18 | 100.0% |
| rto | 26 | 26 | 100.0% |

## Accuracy by Language
| Language | Passed | Total | Accuracy |
|---|---|---|---|
| en | 94 | 94 | 100.0% |
| hi | 69 | 69 | 100.0% |
| hinglish | 88 | 88 | 100.0% |
| ta | 49 | 49 | 100.0% |

## Turn Latency Benchmarks (p50 / p95)
- **Total customer turns timed:** 499 (sleep delay excluded)
- **Turns resolved without Gemini:** **356/499 (71.3%)**
- **Route breakdown:** `{"llm": 143, "fast_confirm": 208, "fast_path": 132, "stop_gate": 15, "ignored": 1}`

| Path | Turns | p50 (ms) | p95 (ms) | Mean (ms) |
|---|---:|---:|---:|---:|
| **Overall** | 499 | 34.0 | 9271.2 | 1701.4 |
| **Rule / Fast-Path (no LLM)** | 356 | 28.2 | 48.3 | 28.2 |
| **Gemini Fallback (LLM)** | 143 | 5983.1 | 14091.6 | 5866.6 |
