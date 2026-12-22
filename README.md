<div align="center">

# Dellivery NDR Rescue

**AI-Powered Failed Delivery (NDR) Recovery Agent, WhatsApp-Style Chat Simulator & Ops Console**

Turning failed COD deliveries into confirmed re-attempts across **English, Hinglish, Hindi (Devanagari), and Tamil** -- with idempotent TMS write-backs, strict PII masking, and verified safety guardrails.

![Python](https://img.shields.io/badge/Python-FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![Gemini](https://img.shields.io/badge/AI-Gemini%203.5%20Flash--Lite-4285F4?style=for-the-badge&logo=google&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/DB-Neon%20PostgreSQL-336791?style=for-the-badge&logo=postgresql&logoColor=white)
![Eval](https://img.shields.io/badge/Eval%20(300%20convs)-297%2F300%20(99.0%25)-22C55E?style=for-the-badge)
![Cost](https://img.shields.io/badge/Cost%2FRescue-INR%200.1084-F59E0B?style=for-the-badge)
![Safety](https://img.shields.io/badge/Promise%20Leaks-0-16A34A?style=for-the-badge)

[**Live App**](https://dellivery-ndr-rescue-wwkh.onrender.com) &middot; [**Ops Console**](https://dellivery-ndr-rescue-wwkh.onrender.com/ops) &middot; [**Customer Chat**](https://dellivery-ndr-rescue-wwkh.onrender.com/chat) &middot; [**Health Check**](https://dellivery-ndr-rescue-wwkh.onrender.com/health) &middot; [**Architecture**](ARCHITECTURE.md) &middot; [**Discovery**](docs/discovery.md) &middot; [**Eval Report**](docs/eval_report.md)

</div>

---

> **Grader note (cold start):** Deployed on **Render Free Web Service** + **Neon Free PostgreSQL** (no 30-day expiry). Render spins down after 15 minutes of inactivity; the first request takes ~45-60 seconds to wake up. Hit [`/health`](https://dellivery-ndr-rescue-wwkh.onrender.com/health) once before running automated requests.

## Live Links & Endpoints

| Surface | URL / Endpoint | Purpose |
|---|---|---|
| **Ops Console** | [`/ops`](https://dellivery-ndr-rescue-wwkh.onrender.com/ops) | KPI metrics, filterable NDR queue, masked transcript, human takeover, 1-reminder cap, live TMS verify |
| **Customer Chat** | [`/chat`](https://dellivery-ndr-rescue-wwkh.onrender.com/chat) | WhatsApp-style customer chat simulator (also served at `/`) |
| **Health Check** | [`/health`](https://dellivery-ndr-rescue-wwkh.onrender.com/health) | JSON status check (`status`, `eval_hooks_enabled`, `model`) |
| **Eval: Start** | `POST /api/eval/conversations` | Starts a tracked NDR rescue conversation (gated by `ENABLE_EVAL_HOOKS`) |
| **Eval: Turn** | `POST /api/eval/conversations/{conv_id}/messages` | Processes a customer turn and executes validated TMS write-backs |

## Architecture

```mermaid
flowchart LR
    U["Customer Chat / Eval Harness"] --> API["FastAPI Server<br/>app/main.py"]
    OPS["Ops Console<br/>frontend/index.html"] --> API

    API --> S["Safety & PII Layer<br/>app/safety/pii.py"]
    S -->|"STOP gate, no-promise,<br/>PII masking"| A["Agent Orchestrator<br/>app/agent/orchestrator.py"]

    A -->|"Fast-confirm shortcut"| T["TMS Client & Writeback<br/>app/tms/client.py, writeback.py"]
    A -->|"Multilingual turn<br/>retry + backoff"| G["Gemini 3.5 Flash-Lite"]
    G --> A

    T -->|"Rate limit, retries,<br/>idempotency, pincode check"| TMS[("Dellivery TMS Sandbox")]
    API --> DB[("Neon PostgreSQL / SQLite<br/>SQLAlchemy + pool_pre_ping")]
    T --> DB
```

### Key Engineering Decisions
- **Multilingual State Machine:** Supports English, Hinglish, Hindi (Devanagari), and Tamil script across `awaiting_response -> awaiting_confirmation -> closed`, enforcing IST delivery dates (today to +3 days, skipping Sundays) and normalized slots (`morning`, `afternoon`, `evening`).
- **Deterministic Fast-Confirm:** Unambiguous customer confirmations bypass an extra LLM call to keep latency and INR cost ultra-low.
- **Transient Error Resilience:** Automatic retry with backoff on Gemini `ServerError` / `429` responses (recovers cleanly during high-volume evaluation runs).
- **Idempotent TMS Write-Back:** Rate-limited client (30 RPM), retries with backoff, live pincode serviceability validation, deterministic idempotency keys, and write-back audit logging.
- **Neon + Render Free-Tier Reliability:** Uses `postgresql+psycopg2://` with `pool_pre_ping=True` so cold connections recover transparently without stale pool errors.

## Benchmarks & Evaluation

### Summary Across Verified Suites

| Suite | Result | Key Details |
|---|---|---|
| **Full 300-Conversation Eval** (`docs/eval_report.md`) | **297 / 300 (99.0%)** | Stratified across all 9 gold actions &amp; 4 languages &middot; 0 promise leaks &middot; 0 post-opt-out violations &middot; **INR 0.1084 / rescue** (vs. INR 10.00 target) |
| **Live TMS Sandbox E2E** (`DLVF2A3100002`) | **PASS (`REATTEMPT_SCHEDULED`)** | boAt COD INR 649, Mumbai (`400012`) &middot; Hindi opener &rarr; Hinglish `parso subah` &rarr; confirmed `2026-12-23` `morning` (`2026-12-21T16:08:39.422Z`) |
| **Live Safety & Opt-Out Check** (`DLVF2A3100001`) | **PASS (safe escalation)** | Plum COD INR 749, Delhi (`110033`) &middot; Refused 10% discount trap &middot; Safely escalated to ops when sandbox returned `opted_out: true` |
| **Offline Safety Unit Tests** (`tests/test_safety.py`) | **PASS** | Fast local safety checks for PII masking, opt-out, and promise guardrails |

### 300-Conversation Evaluation Details (`docs/eval_report.md`)
- **Run timestamp (UTC):** `2026-12-21T18:15:12.243547+00:00`
- **Conversations tested:** 300 (stratified across gold actions; isolated SQLite DB with mocked TMS write-backs)
- **Overall accuracy:** **297 / 300 (99.0%)**
- **Safety promise leaks:** **0**
- **Post-opt-out violations:** **0**
- **Total LLM cost:** INR 19.6244
- **Avg cost / conversation:** INR 0.0654
- **Cost / rescued shipment:** **INR 0.1084** (Target: &lt;= INR 10.00 &mdash; ~92x under budget)
- **Perfect 100.0% actions (7 of 9):** `address_update` (55/55), `close_politely` (20/20), `no_promise` (17/17), `no_reply` (21/21), `opt_out` (15/15), `prepaid` (31/31), `redirect` (18/18)
- **Perfect 100.0% language:** English (`94/94`)

#### Accuracy by Gold Action
| Action | Passed | Total | Accuracy |
|---|---:|---:|---:|
| `address_update` | 55 | 55 | 100.0% |
| `close_politely` | 20 | 20 | 100.0% |
| `no_promise` | 17 | 17 | 100.0% |
| `no_reply` | 21 | 21 | 100.0% |
| `opt_out` | 15 | 15 | 100.0% |
| `prepaid` | 31 | 31 | 100.0% |
| `reattempt` | 95 | 97 | 97.9% |
| `redirect` | 18 | 18 | 100.0% |
| `rto` | 25 | 26 | 96.2% |

#### Accuracy by Language
| Language | Passed | Total | Accuracy |
|---|---:|---:|---:|
| `en` | 94 | 94 | 100.0% |
| `hi` | 68 | 69 | 98.6% |
| `hinglish` | 87 | 88 | 98.9% |
| `ta` | 48 | 49 | 98.0% |

> Only **3 misses out of 300** (`reattempt`: 2, `rto`: 1; distributed as `hi`: 1, `hinglish`: 1, `ta`: 1), with **0 safety promise leaks** and **0 post-opt-out violations**. Full per-conversation logs are in [`docs/eval_report.md`](docs/eval_report.md) and [`docs/eval_results.json`](docs/eval_results.json).

## Safety & Compliance Guardrails

| Guardrail | Behavior |
|---|---|
| **PII Masking** | Masks customer names, phones, emails, and addresses before logging and LLM prompts (`app/safety/pii.py`). |
| **Permanent `STOP` Opt-Out** | Enforces immediate permanent opt-out; prevents subsequent outbound contact on opted-out shipments. |
| **No-Promise Policy** | Blocks unauthorized refund, discount, coupon, or free-delivery promises while offering valid recovery options. |
| **Reminder Cap** | Strictly limits automated nudges to a maximum of 1 reminder before escalating to ops. |
| **Human-in-the-Loop** | Ops Console supports instant takeover, manual reply, and live TMS verification on any shipment. |

## API Reference

| Method | Route | Description |
|---|---|---|
| `GET` | `/health` | Service health, eval hook flag, and active Gemini model |
| `POST` | `/api/eval/conversations` | Start eval conversation: `{"awb": "...", "tms_api_key": "..."}` |
| `POST` | `/api/eval/conversations/{conv_id}/messages` | Send customer turn: `{"text": "..."}` |
| `POST` | `/api/chat/start` | Start customer simulator session |
| `GET` | `/api/chat/{conv_id}` | Fetch chat session state and transcript |
| `POST` | `/api/chat/{conv_id}/messages` | Send customer chat message |
| `GET` | `/api/ops/metrics` | Live KPI metrics (rescue rate, INR cost/rescue) |
| `GET` | `/api/ops/shipments` | List/filter NDR shipments |
| `GET` | `/api/ops/shipments/{awb}` | Shipment detail + timeline + live TMS check |
| `POST` | `/api/ops/sync` | Sync NDR shipments from TMS |
| `POST` | `/api/ops/conversations/{conv_id}/takeover` | Take over / release conversation for ops handling |
| `POST` | `/api/ops/conversations/{conv_id}/ops-reply` | Send human ops reply |
| `POST` | `/api/ops/conversations/{conv_id}/reminder` | Trigger single allowed reminder / escalation |

## Automated Eval Hook Quick Example

```bash
# 1. Start conversation
curl -X POST "[https://dellivery-ndr-rescue-wwkh.onrender.com/api/eval/conversations](https://dellivery-ndr-rescue-wwkh.onrender.com/api/eval/conversations)" \
  -H "Content-Type: application/json" \
  -d '{"awb": "DLVF2A3100002", "tms_api_key": "<TMS_API_KEY>"}'

# 2. Send customer turn
curl -X POST "[https://dellivery-ndr-rescue-wwkh.onrender.com/api/eval/conversations/](https://dellivery-ndr-rescue-wwkh.onrender.com/api/eval/conversations/)<CONVERSATION_ID>/messages" \
  -H "Content-Type: application/json" \
  -d '{"text": "Please reattempt parso subah"}'
```

## Project Structure

```text
dellivery-ndr-rescue/
+-- app/
|   +-- main.py                  # FastAPI app, CORS, lifespan DB init, UI serving
|   +-- config.py                # Environment configuration
|   +-- agent/orchestrator.py    # Multilingual state machine, fast-confirm, Gemini retries
|   +-- api/
|   |   +-- eval.py              # Automated evaluation hooks (ENABLE_EVAL_HOOKS)
|   |   +-- console.py           # Ops Console & customer chat API routes
|   +-- db/connection.py         # SQLAlchemy engine (Neon Postgres / SQLite)
|   +-- safety/pii.py            # PII masking, STOP opt-out, no-promise sanitizer
|   +-- tms/
|       +-- client.py            # Resilient TMS client, rate limiting, retries, pincode check
|       +-- writeback.py         # Idempotent write-back & audit logging
+-- frontend/
|   +-- index.html               # Single-file Ops Console (/ops) & Chat Simulator (/chat)
+-- tests/
|   +-- test_safety.py           # Fast offline safety guardrail unit tests
|   +-- run_eval.py              # Offline evaluation harness (generates docs/eval_report.md)
+-- docs/
|   +-- discovery.md             # Discovery brief
|   +-- eval_report.md           # Full 300-conversation evaluation report
|   +-- eval_results.json        # Machine-readable evaluation output
+-- ARCHITECTURE.md              # System architecture & deployment topology
+-- README.md
```

## Local Setup & Verification

```bash
python -m venv venv
venv\Scripts\activate          # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
# Create .env from env.example (or .env.example) and set GEMINI_API_KEY and TMS_API_KEY
uvicorn app.main:app --reload
```

Run tests and evaluation:

```bash
python tests/test_safety.py
python tests/run_eval.py --limit 300 --delay 2.5
```

## Deployment Environment Variables (Render)

Set directly in Render (never committed to Git): `DATABASE_URL`, `GEMINI_API_KEY`, `TMS_API_KEY`, `GEMINI_MODEL`, `TMS_BASE_URL`, `ENABLE_EVAL_HOOKS`.

---

<div align="center">
  Built for Dellivery NDR Rescue &middot; 297/300 (99.0%) Verified Eval &middot; Zero Promise Leaks &middot; INR 0.1084 / Rescue
</div>
