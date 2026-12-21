# Architecture - Dellivery NDR Rescue

## System Flow
```text
[Customer Web Chat / Eval Harness]
            |
            v
     [FastAPI Server]  <---->  [Ops Console (frontend/index.html)]
       |         |
       |         +--> [PII Masker & M6 Safety Guardrails]
       |         |          - Permanent STOP opt-out gate
       |         |          - No-promise reply sanitizer
       |         |          - Max 1-reminder escalation cap
       |         v
       |   [Agent Orchestrator]
       |     - Deterministic fast-confirm helper
       |     - Gemini (gemini-3.5-flash-lite) + retry/backoff
       |     - IST date & slot validator (today..+3d, no Sundays)
       |
       +--> [TMS Client & Idempotent Writeback] --> [Dellivery TMS Sandbox]
       |      - Rate limiting, retries, pagination
       |      - Live pincode serviceability check
       |      - Deterministic idempotency keys + audit logs
       |
       v
[Neon Free Postgres / Local SQLite via SQLAlchemy]
  shipments | conversations | messages | timeline_events | writeback_logs
```

## Modules
- **`app/api/eval.py`:** Automated grading endpoints gated by `ENABLE_EVAL_HOOKS` (`POST /api/eval/conversations`, `POST /api/eval/conversations/{conv_id}/messages`).
- **`app/api/console.py`:** Ops KPI metrics, filtered shipment queue, shipment detail with live TMS verification, human takeover/ops reply, 1-reminder escalation trigger, and customer web chat APIs (`/api/chat/*`).
- **`app/agent/orchestrator.py`:** Multilingual state machine (`awaiting_response` -> `awaiting_confirmation` -> `closed`), deterministic fast-confirm shortcut, automatic retry/backoff on transient Gemini `ServerError`/`429` responses, and per-conversation token/INR cost tracking.
- **`app/safety/pii.py`:** Masks customer names, phones, emails, and addresses before logging or LLM calls; blocks unauthorized discounts/refunds/free-delivery promises; enforces permanent `STOP` opt-out.
- **`app/tms/client.py` & `app/tms/writeback.py`:** Resilient sandbox client, IST date/slot normalization (EN/Hinglish/Hindi/Tamil), deterministic idempotency keys, and write-back audit logging.
- **`frontend/index.html`:** Single-file Ops Console (`/ops`) and WhatsApp-style Customer Chat simulator (`/chat`) served directly by FastAPI.

## Deployment Topology & Cold-Start Note
- **Compute:** Render Free Web Service (`uvicorn app.main:app --host 0.0.0.0 --port $PORT`). Live at https://dellivery-ndr-rescue-wwkh.onrender.com. Spins down after 15 minutes of inactivity; the first incoming request takes ~45-60 seconds to wake the container.
- **Database:** Neon Free PostgreSQL (no 30-day expiry, scales to zero after 5 idle minutes with fast wake-up). SQLAlchemy connects using `psycopg2-binary` with `pool_pre_ping=True` and `pool_recycle=300`.
- **Secrets:** `DATABASE_URL`, `GEMINI_API_KEY`, `TMS_API_KEY`, `GEMINI_MODEL`, `TMS_BASE_URL`, and `ENABLE_EVAL_HOOKS` are configured in Render environment variables and excluded from Git.
