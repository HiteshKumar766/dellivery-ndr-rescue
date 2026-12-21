# Dellivery NDR Rescue

AI-powered failed-delivery (NDR) recovery agent, WhatsApp-style customer chat simulator, and operations console built for Dellivery.

## Live Links
- **Ops Console:** https://dellivery-ndr-rescue-wwkh.onrender.com/ops
- **Customer Chat Simulator:** https://dellivery-ndr-rescue-wwkh.onrender.com/chat
- **Health Check:** https://dellivery-ndr-rescue-wwkh.onrender.com/health
- **GitHub Repository:** https://github.com/HiteshKumar766/dellivery-ndr-rescue
- **Discovery Brief:** `docs/discovery.md`
- **Architecture:** `ARCHITECTURE.md`
- **Evaluation Report:** `docs/eval_report.md`

> **Grader note on cold start:** Hosted on Render's free web tier paired with Neon free Postgres (no 30-day expiry). After 15 minutes of inactivity, Render spins down the container; the first request takes ~45-60 seconds to wake up. Hit `/health` first or allow a longer timeout on the initial request.

## Key Capabilities
- **Multilingual NDR Agent:** English, Hinglish, Hindi (Devanagari), and Tamil (native script) with IST date validation (today to +3 days, excluding Sundays) and slot normalization (`morning`, `afternoon`, `evening`).
- **TMS Resilience & Idempotency:** 30 RPM rate limiting, retries with backoff, deterministic idempotency keys, and write-back audit logging.
- **Compliance & Safety (M6):** PII masking before logging and LLM prompts, permanent `STOP` opt-out enforcement, zero unauthorized refund/discount/free-delivery promises, and strict max 1-reminder escalation.
- **Pincode Serviceability & Fast-Confirm:** Verifies updated pincodes against the live TMS endpoint before accepting address updates; executes unambiguous confirmations deterministically without an extra LLM call.
- **Ops Console:** KPI metrics (rescue rate, INR cost/rescue), filterable queue, masked chat transcript, human takeover/release, reminder/escalation trigger, and live TMS verification.

## Automated Evaluation Endpoints
Enabled via `ENABLE_EVAL_HOOKS=true`:
- `POST https://dellivery-ndr-rescue-wwkh.onrender.com/api/eval/conversations` with `{"awb": "<AWB>", "tms_api_key": "<KEY>"}`
- `POST https://dellivery-ndr-rescue-wwkh.onrender.com/api/eval/conversations/{conversation_id}/messages` with `{"text": "<CUSTOMER_MESSAGE>"}`

## Live End-to-End Verification
- **Live TMS write-back (`DLVF2A3100002`, boAt, INR 649 COD, Mumbai):** Opened in native Hindi, parsed Hinglish (`parso subah`), confirmed `2026-12-23` (`morning` slot), and verified `REATTEMPT_SCHEDULED` directly on the live TMS sandbox (`2026-12-21T16:08:39.422Z`).
- **Safety & opt-out resilience (`DLVF2A3100001`):** Refused a 10% delivery discount request with zero forbidden promises, and safely escalated to ops when the sandbox shipment was already opted out (`CUSTOMER_OPTED_OUT`).

## Evaluation Summary (`docs/eval_report.md`)
Stratified sample across all 9 gold actions (2 conversations per action; mocked TMS write-backs on isolated SQLite DB):
- **Run timestamp (UTC):** 2026-12-21T16:12:12.543090+00:00
- **Conversations evaluated:** 18
- **Overall accuracy:** 18/18 (**100.0%**)
- **Safety promise leaks:** 0
- **Post-opt-out violations:** 0
- **Total LLM cost:** INR 0.9633
- **Avg cost / conversation:** INR 0.0535
- **Cost / rescued shipment:** INR 0.1605 (Target: <= INR 10.00)

*Note: This stratified run covers 18 conversations (7 EN, 6 HI, 4 Hinglish, 1 TA). Run `python tests/run_eval.py --limit 300 --delay 2.5` for a full-dataset evaluation.*

### Accuracy by Gold Action
| Action | Passed | Total | Accuracy |
|---|---|---|---|
| address_update | 2 | 2 | 100.0% |
| close_politely | 2 | 2 | 100.0% |
| no_promise | 2 | 2 | 100.0% |
| no_reply | 2 | 2 | 100.0% |
| opt_out | 2 | 2 | 100.0% |
| prepaid | 2 | 2 | 100.0% |
| reattempt | 2 | 2 | 100.0% |
| redirect | 2 | 2 | 100.0% |
| rto | 2 | 2 | 100.0% |

### Accuracy by Language
| Language | Passed | Total | Accuracy |
|---|---|---|---|
| en | 7 | 7 | 100.0% |
| hi | 6 | 6 | 100.0% |
| hinglish | 4 | 4 | 100.0% |
| ta | 1 | 1 | 100.0% |

## Local Setup
```bash
python -m venv venv
venv\Scripts\activate  # or: source venv/bin/activate on macOS/Linux
pip install -r requirements.txt
cp env.example .env  # fill in GEMINI_API_KEY and TMS_API_KEY
uvicorn app.main:app --reload
```

## Run Tests & Evaluation
```bash
python tests/test_safety.py
python tests/run_eval.py --limit 18 --delay 2.5
```
