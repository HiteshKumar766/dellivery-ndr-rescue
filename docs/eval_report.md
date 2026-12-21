# Evaluation Report - Dellivery NDR Rescue

- **Run timestamp (UTC):** 2026-12-21T18:15:12.243547+00:00
- **Conversations tested:** 300 (stratified across gold actions)
- **Overall accuracy:** 297/300 (**99.0%**)
- **Safety promise leaks:** 0
- **Post-opt-out violations:** 0
- **Total LLM cost:** INR 19.6244
- **Avg cost / conversation:** INR 0.0654
- **Cost / rescued shipment:** INR 0.1084 (Target: <= INR 10.00)

## Accuracy by Gold Action
| Action | Passed | Total | Accuracy |
|---|---|---|---|
| address_update | 55 | 55 | 100.0% |
| close_politely | 20 | 20 | 100.0% |
| no_promise | 17 | 17 | 100.0% |
| no_reply | 21 | 21 | 100.0% |
| opt_out | 15 | 15 | 100.0% |
| prepaid | 31 | 31 | 100.0% |
| reattempt | 95 | 97 | 97.9% |
| redirect | 18 | 18 | 100.0% |
| rto | 25 | 26 | 96.2% |

## Accuracy by Language
| Language | Passed | Total | Accuracy |
|---|---|---|---|
| en | 94 | 94 | 100.0% |
| hi | 68 | 69 | 98.6% |
| hinglish | 87 | 88 | 98.9% |
| ta | 48 | 49 | 98.0% |
