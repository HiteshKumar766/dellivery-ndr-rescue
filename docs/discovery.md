# Dellivery NDR Rescue
### Discovery & Scoping Note

> **Project objective:** Reduce Return-to-Origin (RTO) losses by turning failed delivery attempts into timely, intelligent customer conversations and verified delivery actions.

**Engagement:** 5-Day Engineering Pilot  
**Pilot measurement period:** 4 Weeks  
**Business owner:** Last-Mile Operations  
**Primary users:** NDR Operations Desk, D2C Brands and COD Customers

---

## 1. Business Context & Stakeholders

Dellivery serves 2,000+ D2C brands across India. Approximately 18% of Cash-on-Delivery (COD) shipments fail on the first delivery attempt, creating Non-Delivery Reports (NDRs) and putting otherwise recoverable orders at risk of Return-to-Origin (RTO).

The rescue initiative involves five key stakeholder groups:

| Stakeholder | Role & Expectations |
|---|---|
| **COD Customers** | End buyers communicating in English, Hinglish, Hindi (Devanagari) and Tamil. Need convenient, language-aware delivery resolution. |
| **NDR Operations Desk** | A 40-agent team in Gurugram, led by Fatima. Needs live shipment visibility, conversation history and one-click human takeover. |
| **Last-Mile Leadership** | Led by Ritu Malhotra. Owns RTO reduction, SLA adherence and operational efficiency. Target: under ₹10 per rescued shipment. |
| **D2C Brands** | Dellivery's 2,000+ clients. Each RTO costs approximately ₹150–₹200 in reverse logistics. Unauthorized discounts, refunds and free-delivery promises are prohibited. |
| **Delivery Couriers** | Depend on accurate TMS instructions for subsequent delivery attempts. Duplicate rescheduling creates operational disruption and potential courier penalties. |

## 2. Existing Workflow & Business Pain

### The current failure loop

1. A COD shipment fails its first delivery attempt, generating an NDR in the legacy Transport Management System (TMS).
2. The NDR operations team receives the failed-delivery information through spreadsheets.
3. Agents manually call customers to understand the failure and arrange another attempt.
4. Only approximately 35% of customers are reached.
5. Delayed customer contact often means the shipment has already entered the RTO process.

**The business impact:**

- Approximately 18% of COD shipments fail on the first attempt.
- Pilot brands currently experience a 31% RTO rate.
- Manual outreach cannot consistently meet the 30-minute post-failure contact window.
- Language barriers and repetitive calling limit the operations team's ability to scale.

### The proposed intervention

Replace delayed, manual follow-ups with an AI-powered, multilingual NDR recovery workflow.

The agent will engage customers promptly, understand the reason for delivery failure, collect the information required to resolve it, and execute validated updates through the TMS.

**Core principle: A conversation is not a rescue until the requested operational action is successfully recorded and, ultimately, the shipment is recovered.**

## 3. Success Metrics & Measurement Framework

The pilot will be evaluated against measurable business outcomes rather than chatbot activity alone.

| Metric | Baseline | 4-Week Target | Operational Definition |
|---|---:|---:|---|
| **RTO Rate** | 31% | **< 24%** | Returned-to-origin shipments / total COD shipments |
| **Re-attempt Success Rate** | TBD | **> 70%** | Successfully delivered re-attempts / re-attempts booked |
| **Median Time to Resolve** | Hours / days | **< 2 hours** | Time from NDR creation to confirmed TMS write-back |
| **First Outreach Time** | Inconsistent | **< 30 minutes** | Time from NDR creation to first customer outreach |
| **Contact Rate** | ~35% | **> 75%** | Customers who reply / eligible NDR shipments |
| **Resolution Rate** | TBD | **> 75% target** | Confirmed valid outcomes / contacted customers |
| **Cost per Rescued Shipment** | Manual labor | **< ₹10** | LLM and infrastructure cost / successfully rescued shipments |
| **Safety & Reliability** | TBD | **Zero violations** | No duplicate re-attempts, no PII leaks in LLM logs and 100% STOP compliance |

*Measurement note: A requested reschedule, a confirmed TMS update and a successfully delivered shipment are three distinct states. They will be tracked separately to prevent inflated rescue figures.*

Week-one monitoring will establish the operational baseline for metrics currently marked TBD.

## 4. Scope Definition

### In Scope — 5-Day Pilot

**A. Resilient TMS Integration**

- Use paginated polling of `GET /v1/ndr` as the primary event-discovery mechanism, since webhooks may drop events.
- Support an optional webhook listener.
- Enforce a shared, per-API-key rate limit of 30 requests per minute.
- Implement exponential backoff with jitter for transient server errors.
- Use deterministic `Idempotency-Key` values for write operations.
- Reconcile shipment state before retrying writes with ambiguous outcomes.

**B. Multilingual, Reason-Specific AI Agent**

The agent will use controlled workflows based on the NDR reason:

| NDR Scenario | Required Customer Interaction |
|---|---|
| **Customer Unavailable / Not Reachable** | Collect a valid re-attempt date (today to +3 days, IST, excluding Sundays) and a delivery slot: morning, afternoon or evening. |
| **Address Issue** | Collect house/flat details, landmark and six-digit pincode. Verify pincode serviceability using `GET /v1/pincodes/{pincode}` before updating the TMS. |
| **COD Not Ready** | Offer an optional switch to prepaid through `POST /payment-mode`. The TMS handles payment-link generation. |
| **Not Ordered / Customer Refused** | Politely verify customer intent. Do not pressure the customer. Confirm RTO when the customer insists on refusal. |
| **Abusive / Off-topic** | De-escalate, maintain professional language and close the conversation politely where appropriate. |

The agent will support English, Hinglish, Hindi and Tamil, with native-script responses wherever practical.

**C. Follow-up & Customer Opt-out**

- Send a maximum of one reminder when a customer does not respond.
- Escalate unresolved cases to the NDR operations desk.
- Treat `STOP` as an immediate, persistent opt-out.
- Register opt-out through `POST /opt-out`.
- Never restart automated outreach for an opted-out customer unless valid consent is obtained.

**D. Customer Chat & Operations Console**

Deliver a WhatsApp-style web chat interface and an operations dashboard featuring:

- Live NDR shipment list with filters and search.
- Individual customer conversation views.
- Per-shipment chronological activity timeline.
- Human takeover and automation handoff controls.
- Operational metrics for contacted, resolved, rescued and time to resolve.

**E. Privacy & Safety Controls**

- Apply deterministic PII masking to names, phone numbers and addresses before LLM requests and application logs.
- Keep actual customer information within controlled application/TMS storage.
- Store API credentials securely in environment variables.
- Block unauthorized refund, discount and free-delivery promises.
- Validate AI-generated actions against deterministic business rules before execution.

### Out of Scope — Initial Pilot

| Excluded Capability | Reason |
|---|---|
| Official WhatsApp Business API / Meta BSP onboarding | Replaced by a controlled WhatsApp-style web interface for rapid pilot delivery. |
| Payment gateway integration and refund processing | Payment-link generation remains the responsibility of the TMS. |
| Refunds, discounts and promotional offers | Not authorized by participating brands. |
| Courier mobile-app modification | Existing courier infrastructure remains unchanged. |
| Replacement of the legacy TMS | Dellivery's existing system remains the operational source of truth. |
| Automated outbound voice calling | Deferred to a post-pilot phase. |

## 5. Key Risks & Mitigation Strategy

| Risk | Potential Impact | Mitigation |
|---|---|---|
| **Lost TMS write response** | A successful update could be repeated, creating duplicate delivery attempts. | Deterministic `Idempotency-Key` per action and pre-retry shipment-state verification through `GET /v1/shipments/{awb}`. |
| **30 RPM limit and random HTTP 500s** | Missed updates, rate-limit violations and stalled polling. | Shared asynchronous token-bucket rate limiter, exponential backoff with jitter and persistent local operation state. |
| **Unserviceable pincode** | Address update rejected by the TMS or delivery failure repeated. | Mandatory `GET /v1/pincodes/{pincode}` validation before address write-back; request correction or escalate. |
| **PII exposure to LLM providers** | Customer privacy and compliance risk. | Deterministic regex/entity-based PII scrubbing before every LLM call and log statement. |
| **Unauthorized promises or incorrect AI decisions** | Brand policy violations and customer dissatisfaction. | Hybrid state machine, strict prompt constraints, structured outputs and deterministic response/action validation. |
| **Dropped webhook events** | Eligible NDR shipments may never enter the recovery workflow. | Scheduled, paginated TMS polling as the source of truth, with AWB/NDR-level deduplication. |

## 6. Proposed Solution Principles

The pilot will follow five engineering principles:

1. **TMS as the source of truth:** The application must verify operational changes rather than assume they succeeded.
2. **AI for understanding, deterministic code for execution:** The LLM interprets customer intent; validated business logic controls actual TMS actions.
3. **Multilingual by design:** Customers should be able to resolve delivery issues naturally in their preferred language.
4. **Human control remains available:** Uncertain, sensitive or unresolved cases must be handed over to operations.
5. **Reliability over automation volume:** No duplicate actions, unauthorized commitments or repeated outreach after opt-out.

---

### Definition of Pilot Success

The pilot is successful when it demonstrates that Dellivery can contact more customers within the critical post-failure window, resolve eligible NDRs through reliable and multilingual conversations, reduce RTO losses, and execute every operational update safely in the existing TMS.

**The intended outcome is not simply an automated chatbot. It is a reliable NDR recovery system that connects customer intent directly to verified last-mile operations.**