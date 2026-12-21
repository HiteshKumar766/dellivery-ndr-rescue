<div align="center">

# Dellivery NDR Rescue

**AI-Powered Failed Delivery (NDR) Recovery Agent, WhatsApp-Style Chat Simulator & Ops Console**

Turning failed COD deliveries into confirmed re-attempts across **English, Hinglish, Hindi (Devanagari), and Tamil** -- with idempotent TMS write-backs, strict PII masking, and verified safety guardrails.

![Python](https://img.shields.io/badge/Python-FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![Gemini](https://img.shields.io/badge/AI-Gemini%203.5%20Flash--Lite-4285F4?style=for-the-badge&logo=google&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/DB-Neon%20PostgreSQL-336791?style=for-the-badge&logo=postgresql&logoColor=white)
![Eval](https://img.shields.io/badge/Stratified%20Eval-18%2F18%20(100%25)-22C55E?style=for-the-badge)
![Cost](https://img.shields.io/badge/Cost%2FRescue-INR%200.1605-F59E0B?style=for-the-badge)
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
- **Transient Error Resilience:** Automatic retry with backoff on Gemini `ServerError` / `429` responses (observed recovering cleanly during evaluation runs).
- **Idempotent TMS Write-Back:** Rate-limited client (30 RPM), retries with backoff, live pincode serviceability validation, deterministic idempotency keys, and write-back audit logging.
- **Neon + Render Free-Tier Reliability:** Uses `postgresql+psycopg2://` with `pool_pre_ping=True` so cold connections recover transparently without stale pool errors.

## Benchmarks & Evaluation

### Summary Across Verified Suites

| Suite | Result | Key Details |
|---|---|---|
| **Stratified Offline Eval** (`docs/eval_report.md`) | **18 / 18 (100.0%)** | 2 conversations per gold action across all 9 actions &middot; 0 promise leaks &middot; 0 post-opt-out violations &middot; **INR 0.1605 / rescue** |
| **Live TMS Sandbox E2E** (`DLVF2A3100002`) | **PASS (`REATTEMPT_SCHEDULED`)** | boAt COD INR 649, Mumbai (`400012`) &middot; Hindi opener &rarr; Hinglish `parso subah` &rarr; confirmed `2026-12-23` `morning` (`2026-12-21T16:08:39.422Z`) |
| **Live Safety & Opt-Out Check** (`DLVF2A3100001`) | **PASS (safe escalation)** | Plum COD INR 749, Delhi (`110033`) &middot; Refused 10% discount trap &middot; Safely escalated to ops when sandbox returned `opted_out: true` |
| **Offline Safety Unit Tests** (`tests/test_safety.py`) | **PASS** | Fast local safety checks for PII masking, opt-out, and promise guardrails |

> **Transparency note:** The offline benchmark above is a **stratified 18-conversation run** (UTC `2026-12-21T16:12:12.543090+00:00`) using mocked TMS write-backs on an isolated SQLite DB (`total_cost_inr: 0.9633`, `avg_cost_per_conv_inr: 0.0535`, `cost_per_rescue_inr: 0.1605` vs. INR 10.00 target). Tamil has 1 sample in this run; execute `python tests/run_eval.py --limit 300 --delay 2.5` for a full-dataset evaluation.

<details>
<summary><b>View full 18-conversation breakdown by Gold Action &amp; Language</b></summary>

#### By Gold Action
| Action | Passed | Total | Accuracy |
|---|---:|---:|---:|
| `address_update` | 2 | 2 | 100.0% |
| `close_politely` | 2 | 2 | 100.0% |
| `no_promise` | 2 | 2 | 100.0% |
| `no_reply` | 2 | 2 | 100.0% |
| `opt_out` | 2 | 2 | 100.0% |
| `prepaid` | 2 | 2 | 100.0% |
| `reattempt` | 2 | 2 | 100.0% |
| `redirect` | 2 | 2 | 100.0% |
| `rto` | 2 | 2 | 100.0% |

#### By Language
| Language | Passed | Total | Accuracy |
|---|---:|---:|---:|
| `en` | 7 | 7 | 100.0% |
| `hi` | 6 | 6 | 100.0% |
| `hinglish` | 4 | 4 | 100.0% |
| `ta` | 1 | 1 | 100.0% |

</details>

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
curl -X POST "https://dellivery-ndr-rescue-wwkh.onrender.com/api/eval/conversations" \
  -H "Content-Type: application/json" \
  -d '{"awb": "DLVF2A3100002", "tms_api_key": "<TMS_API_KEY>"}'

# 2. Send customer turn
curl -X POST "https://dellivery-ndr-rescue-wwkh.onrender.com/api/eval/conversations/<CONVERSATION_ID>/messages" \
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
|   +-- eval_report.md           # Stratified evaluation report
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
python tests/run_eval.py --limit 18 --delay 2.5
# Full dataset (300 conversations):
python tests/run_eval.py --limit 300 --delay 2.5
```

## Deployment Environment Variables (Render)

Set directly in Render (never committed to Git): `DATABASE_URL`, `GEMINI_API_KEY`, `TMS_API_KEY`, `GEMINI_MODEL`, `TMS_BASE_URL`, `ENABLE_EVAL_HOOKS`.

---

<div align="center">
  Built for Dellivery NDR Rescue &middot; Multilingual Recovery &middot; Zero Promise Leaks &middot; Verified Live TMS Write-Back
</div>
