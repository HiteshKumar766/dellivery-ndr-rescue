# Architecture - Dellivery NDR Rescue

## System Flow
```mermaid
flowchart LR
    U["Customer Web Chat / Eval Harness"] --> API["FastAPI Server<br/>app/main.py"]
    OPS["Ops Console<br/>frontend/index.html"] --> API

    API --> PII["PII Masker & M6 Safety<br/>app/safety/pii.py"]
    PII -->|"Permanent STOP gate<br/>PII masking"| ORCH["Agent Orchestrator<br/>app/agent/orchestrator.py"]

    ORCH -->|"71.3% zero-LLM turns<br/>(stop_gate, fast_path, fast_confirm)"| VAL["IST Date/Slot Validator<br/>& Safety Sanitizer"]
    ORCH -->|"28.7% complex/safety turns<br/>singleton client, 15s timeout, 384 tok"| LLM["Gemini 3.5 Flash-Lite<br/>retry + backoff"]
    LLM --> VAL

    VAL --> WB["Idempotent Writeback<br/>app/tms/writeback.py"]
    WB --> TMS_C["TMS Client (30 RPM)<br/>app/tms/client.py"]
    TMS_C -->|"429/5xx backoff +<br/>lost-response reconciliation"| TMS[("Dellivery TMS Sandbox")]

    API --> DB[("Neon Free Postgres / SQLite<br/>SQLAlchemy + pool_pre_ping")]
    WB --> DB
```

## Hybrid Fast Router (Rule-First + LLM Fallback)
Unambiguous high-volume turns resolve deterministically without an LLM call (**356 / 499 = 71.3%** of turns on the 300-conversation eval, median **28.2 ms** at INR 0):

1. **`stop_gate` (15 turns, 3.0%):** Permanent opt-out (`STOP` / multilingual equivalents) checked first before any routing or LLM call.
2. **`fast_confirm` (208 turns, 41.7%):** Unambiguous confirmation replies when `state == "awaiting_confirmation"` (`yes`, `haan`, `हाँ`, `ஆம், சரி`, `Yes, correct`, etc.).
3. **`fast_path` (132 turns, 26.5%):** Conservative Turn-1 rule router for clean `reattempt` (valid IST date + normalized slot; checks Tamil `நாளை மறுநாள்` day_offset=2 before `நாளை` day_offset=1), `prepaid`, and `rto` requests.
4. **`llm` fallback (143 turns, 28.7%):** Questions (`?`), address/pincode edits, Sundays/out-of-window dates, negations, mixed intents, discounts/refunds (`no_promise`), abuse (`close_politely`), and prompt injections (`redirect`) always route to **Gemini 3.5 Flash-Lite** using a reused singleton `genai.Client`, `HttpOptions(timeout=15000)`, and `max_output_tokens=384`.
5. **Post-generation sanitizer:** Every outgoing reply passes `check_and_sanitize_reply()` before storage or delivery, blocking unauthorized discount, refund, coupon, cashback, or free-delivery promises.

## Lost-Response Reconciliation & Idempotency Flow
Every TMS write (`reattempt`, `address_update`, `prepaid`, `rto`, `opt_out`) prevents double-booking even under dropped HTTP responses, timeouts, or `502`/`503` retries (`app/tms/client.py` lines 186-200 & `app/tms/writeback.py` lines 120-249):

```mermaid
sequenceDiagram
    participant Orch as Agent Orchestrator
    participant WB as writeback.py
    participant DB as Postgres / SQLite<br/>(WritebackLog)
    participant Client as TMSClient
    participant TMS as Dellivery TMS Sandbox

    Orch->>WB: execute_tms_writeback(awb, action, payload)
    WB->>WB: idem_key = make_idempotency_key(awb, action, payload)
    WB->>DB: Query WritebackLog by idempotency_key

    alt Already succeeded or reconciled
        DB-->>WB: existing row (succeeded or reconciled)
        WB-->>Orch: return ok true, deduplicated true
    else New or retryable write
        WB->>DB: Insert/update status = "pending"
        WB->>Client: _idempotent_write(awb, action, path, payload)
        Client->>TMS: POST path (Idempotency-Key header)<br/>30 RPM limiter, 429/5xx/timeout retry + backoff

        alt 2xx Response received
            TMS-->>Client: 200 OK
            Client-->>WB: ok true, reconciled false
            WB->>DB: status = "succeeded", timeline = "tms_write_verified"
            WB-->>Orch: return ok true, reconciled false
        else RuntimeError (lost response / retries exhausted)
            Client->>TMS: GET /v1/shipments/{awb}
            TMS-->>Client: shipment timeline
            alt action found in TMS timeline
                Client-->>WB: reconciled true, shipment
                WB->>DB: status = "reconciled", timeline = "tms_reconciled"
                WB-->>Orch: return ok true, reconciled true
            else action not persisted in TMS
                Client-->>WB: raise RuntimeError
                WB->>DB: status = "failed", shipment.status = "escalated"
                WB-->>Orch: Escalate cleanly to Ops (no blind double-book)
            end
        end
    end
```

## Modules
- **`app/api/eval.py`:** Automated grading endpoints gated by `ENABLE_EVAL_HOOKS` (`POST /api/eval/conversations`, `POST /api/eval/conversations/{conv_id}/messages`).
- **`app/api/console.py`:** Ops KPI metrics, filtered shipment queue, shipment detail with `masked_text` and live TMS verification, human takeover/ops reply, 1-reminder escalation trigger, and customer web chat APIs (`/api/chat/*`).
- **`app/agent/orchestrator.py`:** Multilingual state machine (`awaiting_response` -> `awaiting_confirmation` -> `closed`), rule-first hybrid router (`stop_gate`, `fast_confirm`, `fast_path`), singleton Gemini client (`timeout=15000`, `max_output_tokens=384`) with retry/backoff, and per-turn route/latency/INR cost telemetry.
- **`app/safety/pii.py`:** Masks customer names, phones, emails, and addresses before logging or LLM calls; blocks unauthorized discounts/refunds/free-delivery promises; enforces permanent `STOP` opt-out.
- **`app/tms/client.py` & `app/tms/writeback.py`:** Per-key 30 RPM rate limiter (`PerKeyRateLimiter`), retry/backoff on `429`/`5xx`/transport errors, pagination, live pincode serviceability check, IST date/slot normalization (EN/Hinglish/Hindi/Tamil), deterministic `Idempotency-Key` generation, `WritebackLog` deduplication, and lost-response reconciliation.
- **`frontend/index.html`:** Single-file Ops Console (`/ops`) with **"View Masked Prompt"** inspection toggle + route telemetry summary and WhatsApp-style Customer Chat simulator (`/chat`) served directly by FastAPI.

## Deployment Topology & Cold-Start Note
- **Compute:** Render Free Web Service (`uvicorn app.main:app --host 0.0.0.0 --port $PORT`). Live at https://dellivery-ndr-rescue-wwkh.onrender.com. Spins down after 15 minutes of inactivity; the first incoming request takes ~45-60 seconds to wake the container.
- **Database:** Neon Free PostgreSQL (no 30-day expiry, scales to zero after 5 idle minutes with fast wake-up). SQLAlchemy connects using `psycopg2-binary` with `pool_pre_ping=True` and `pool_recycle=300`.
- **Secrets:** `DATABASE_URL`, `GEMINI_API_KEY`, `TMS_API_KEY`, `GEMINI_MODEL`, `TMS_BASE_URL`, and `ENABLE_EVAL_HOOKS` are configured in Render environment variables and excluded from Git.
