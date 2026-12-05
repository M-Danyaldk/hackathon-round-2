# KiryanaOS — Master Implementation Plan

**Project:** HackShpere Round 2 · GDG On Campus, COMSATS University Attock  
**Challenge:** Multi-Input Conversational Ordering, Live Stock & Owner Control  
**Status:** Planning complete; implementation requires approval.  
**Target machine:** Windows, 16 GB RAM, CPU only; processor model unknown.  
**Audience:** Development team and AI coding assistants.  
**Scope:** One shop, multiple customers, offline-first business data, cloud-assisted AI.

## 0. How to use this plan

This is the implementation contract. Build the modules in the order specified in section 19, test each phase before proceeding, and keep the competition requirements intact. Do not treat sample orders, UI mockup numbers, or examples in this plan as production logic. Use dynamically imported data and real processing results. Do not begin implementation until the plan is approved.

### Sources and decisions

- **Competition source:** `HackShpere Student Brief — Round 2 (1).pdf`, pages 1–4. Page 1 specifies eight functional requirements and the core rule; page 2 defines engineering rules and live test sequence; page 3 provides the marking rubric and disqualification conditions; page 4 provides seed data and practice scenarios.
- **Visual source:** `KiryanaOS_Redesigned_UI_Images(1).zip`, containing ten 1536 × 1024 PNG references. All ten were inspected. Use the original PNGs as visual references, not as application backgrounds.
- **Approved decisions:** React + Vite, FastAPI, offline SQLite, WhatsApp-style web chat (not real WhatsApp integration), local Faster-Whisper Small INT8, Groq for language and speech fallback, NVIDIA for OCR/vision, ten optimization techniques, single-shop scope, customer phone identification and owner login, CSV/XLSX/JSON imports plus manual entry, customer-language matching, modern professional interface.
- **Proposed implementation details:** Schema, endpoint names, event names, state transitions, default thresholds, timeout budgets and testing targets below are engineering recommendations, not additional organizer requirements. Adjust them only when justified by tests or organizer clarification.
- **Open verification:** Exact Groq and NVIDIA model IDs, endpoint capabilities, quotas and account access; actual CPU performance; Urdu handwriting and speech accuracy; acceptance of a simulated WhatsApp interface. No API, hardware or application benchmark has been run as part of this plan.

## 1. Product objective and scope

Build an agentic shop assistant that accepts natural customer messages, understands mixed Urdu/English/Roman Urdu, retrieves customer history, matches catalog items, checks live stock, calculates bills, manages credit, detects risky requests, and asks the owner to approve sensitive decisions. The system must produce usable invoices, reports, and trace logs, and support order edits without creating duplicate financial effects.

### 1.1 Users

| Role | Responsibilities |
|---|---|
| Customer | Identify themselves, place orders via text/audio/photo, respond to questions, approve substitutes and quotes, request edits, view their own invoices. |
| Owner | Manage catalog and customers, review incoming chats, correct extraction, approve/reject risky requests, pack/deliver orders, record payments, inspect traces, export reports. |
| Judge / demo operator | Load unseen datasets and send previously unseen messages, observe actual processing and inspect generated results. Use authorized demo accounts rather than a separate privileged role. |

### 1.2 Non-negotiable rules

1. **Ask one clear question at a time. Never guess on money-affecting details.**
2. Code for math, models for language. Only deterministic backend services may calculate prices, discounts, stock and credit or commit transactions.
3. Read catalog, customer history, stock and input messages from files or streams. No hardcoded test replies, invoices, product IDs, stock amounts or customer-specific branches.
4. Do not confirm unavailable items or silently substitute products.
5. Do not silently modify packed or delivered orders. Route packed-order edits to the owner; delivered orders require a separate authorized correction workflow.
6. Financial records and inventory must remain consistent across edits, retries, concurrent requests and restarts.
7. Preserve real traces of extraction, pipeline execution, risk flags and token usage. Never fabricate scores, tokens, latency or costs.
8. A cloud model is never an authority for customer identity, permissions, prices, credit limits or stock.

### 1.3 Scope exclusions

No real WhatsApp Business API, payment gateway, delivery GPS tracking, multi-shop tenancy, enterprise CRM, model training, local large LLM or local OCR model in the initial build. No Redis, Kubernetes, external vector database, heavyweight multi-agent framework or DAG scheduler unless later justified. The WhatsApp-style confirmations are delivered inside the web app and can be copied; do not label them as messages actually sent to WhatsApp.

## 2. Requirements and scoring traceability

| ID | Brief requirement | Implementation | Acceptance evidence |
|---|---|---|---|
| R1 | Text, mixed-language voice, handwritten photo | Media adapters, transcription, OCR, language detection, structured extractor, unit normalizer | Real uploads and five-field JSON; Urdu/English/Roman Urdu and dedh/paao/darjan tests |
| R2 | Customer memory | SQLite customer profiles, history, preferences, credit and pending state | Resolve previous product/quantity and ask confirmation |
| R3 | Smart item matching | Alias + fuzzy + semantic candidates, history ranking | Match chawal to correct SKU; clarify when remaining ambiguity changes price; persist owner correction |
| R4 | Live stock, substitutes, discounts, daily pricing, credit | Deterministic services and transactions | Exact substitute difference; thresholds and credit checks; no overselling |
| R5 | Post-confirmation edits | Versioned orders, line deltas, revised invoices and stock/credit changes | Before packing update; after packing alert owner |
| R6 | Risk and anomaly guardrails | Quantity/unit validation, duplicate detection, credit risk and complaint/dispute routing | Two-minute duplicate window, unrealistic quantity, unit conflict, risky new credit, complaints |
| R7 | Owner dashboard | Live board, low-stock, sales, decision queue and owner correction | Functional approvals, status changes and alerts; subsequent matching benefits |
| R8 | Outputs | PDF, chat confirmation, stock report, sales/credit ledger | Download and inspect valid English/Urdu PDFs and current export data |
| E1 | Engineering and traceability | Real input imports, explicit model adapters, deterministic arithmetic and traces | Clean repo; actual JSON, risk flags, calls and usage logs |

| Rubric (brief p.3) | Marks | Breakdown |
|---|---:|---|
| Multi-input & structured extraction | 20 | Voice 6; photo 6; JSON 4; local units 4 |
| Customer memory & smart matching | 15 | History 6; matching 6; corrections 3 |
| Live stock, pricing & order edits | 20 | Stock/substitute 6; business rules 6; edits/diffs 5; packed protection 3 |
| Risk & anomaly guardrails | 20 | Quantity 4; unit 4; duplicate 4; credit 4; complaints and questions 4 |
| Owner dashboard & outputs | 15 | Live board and decisions 8; reports and confirmations 7 |
| Presentation & understanding | 10 | Three-minute demo 4; individual Q&A 6 |
| **Total** | **100** | Tie-break order: risk, stock/edits, extraction |

## 3. Technology stack and setup decisions

| Layer | Technology | Configuration / reason |
|---|---|---|
| Frontend | React, Vite, TypeScript | Responsive UI, reusable components, React Router; CSS variables and component styles; use a lightweight chart/icon library if useful |
| Backend | Python 3.11 (64-bit), FastAPI, Uvicorn | Modular services; Pydantic v2 request/response and extraction validation |
| Database | SQLite + SQLAlchemy 2 + Alembic | Local disk, persistent, WAL, foreign keys on, busy timeout, migrations, short transactions |
| Speech (primary) | Faster-Whisper `small` multilingual | CPU, INT8; preload once; 4 CPU threads initially; one worker; no CUDA |
| Speech (fallback) | Groq audio transcription | Benchmark `whisper-large-v3` and `whisper-large-v3-turbo` if exposed by account; preserve language; configurable model ID |
| Text intelligence | Groq chat API | Select a supported fast model and optional stronger fallback through tests; enforce validated JSON |
| OCR and photo understanding | NVIDIA hosted OCR/vision API | Select a model that actually accepts images and performs Urdu/English handwriting extraction; verify endpoint and payload before coding adapter |
| Media preprocessing | OpenCV / Pillow; PyAV via Faster-Whisper | Safe decode, orientation, resizing and optional contrast; preserve original |
| Matching | Python Unicode normalization, regex, RapidFuzz, SQL | Exact aliases first, ranked fuzzy/semantic candidates next; Groq fallback for semantic ambiguity |
| Concurrency | asyncio + bounded thread executor | Independent reads in parallel; CPU inference off event loop; ordered financial commits |
| Reports | HTML templates + Playwright/Chromium PDF, local Urdu font | RTL shaping, English/Urdu switch, versioned invoices; CSV via Python, XLSX via openpyxl |
| Testing | pytest, HTTPX, Playwright, psutil | Unit, API, integration, UI, performance and failure injection |
| Dev tools | Git, Python venv, Node LTS | Pin versions after smoke tests; no GPU runtime required |

### 3.1 Model downloads and hardware policy

- Download only multilingual Faster-Whisper Small initially (published model weights approximately 486 MB; runtime INT8 does not necessarily shrink the downloaded file). Dependencies, cache and Chromium require additional storage. Do not download OCR, embedding or LLM weights initially.
- Suggested initial parameters: `device=cpu`, `compute_type=int8`, `cpu_threads=4`, `num_workers=1`, `beam_size=5`, VAD enabled, `task=transcribe`, language auto-detection, optional word timestamps for tests. Benchmark beam sizes and threads; do not trade quantity accuracy for speed without evidence.
- Keep model warm in a bounded worker. If Small is too slow, compare Base (approximately 148 MB weights) or make Groq speech primary with local Small as fallback, after approval. CPU model and real latency remain unknown.
- Do not assume a Groq or NVIDIA model exists or is enabled solely because a name appeared in earlier discussion. Before implementing adapters, inspect official provider docs and the authenticated model list, run real text/image/audio smoke requests, confirm response schema, structured output support, timeouts and pricing. Record exact chosen IDs in configuration and README. No secrets in logs or repo.
- Core database and simple text operations work offline; complex text, image OCR and cloud speech fallback require connectivity. An offline photo must be retained and marked awaiting extraction or routed for manual review, not pretended to be read.

### 3.2 Proposed environment configuration

| Setting | Purpose / initial value |
|---|---|
| `APP_ENV`, `APP_SECRET`, `APP_ORIGINS` | Runtime mode, session signing, allowed frontend origins |
| `DATABASE_URL` | `sqlite:///./data/kiryana.db` (resolve against stable app directory) |
| `MEDIA_DIR`, `EXPORT_DIR`, `MODEL_CACHE_DIR` | Local protected storage paths |
| `GROQ_API_KEY`, `GROQ_TEXT_MODEL`, `GROQ_TEXT_FALLBACK_MODEL`, `GROQ_STT_MODEL` | Server-only credentials and verified model IDs |
| `NVIDIA_API_KEY`, `NVIDIA_BASE_URL`, `NVIDIA_VISION_MODEL` | Verified provider endpoint/model |
| `LOCAL_STT_MODEL`, `STT_DEVICE`, `STT_COMPUTE_TYPE`, `STT_CPU_THREADS` | `small`, `cpu`, `int8`, `4` initially |
| `STT_PROVIDER_ORDER` | `local,groq` initially |
| `MAX_IMAGE_MB`, `MAX_AUDIO_MB`, `MAX_AUDIO_SECONDS` | Proposed app limits: 10 MB, 20 MB, 120 s; enforce provider-specific lower limits |
| `API_TIMEOUT_SECONDS`, `MAX_MODEL_RETRIES` | Proposed 15 s per cloud attempt, 1 bounded retry for transient errors; tune after benchmarks |
| `SHOP_TIMEZONE`, `CURRENCY` | `Asia/Karachi`, `PKR` |
| `DUPLICATE_WINDOW_SECONDS` | `120` (brief requirement) |
| `TRACE_RETENTION_DAYS`, `LOG_LEVEL` | Proposed 30-day trace retention and configurable verbosity; no raw secrets |

Ship `.env.example` with placeholders, not keys. Load actual credentials from `.env` outside version control. Validate configuration and report missing provider readiness without crashing the entire application.

## 4. System architecture

```mermaid
flowchart TD
    C[Customer web chat] --> API[FastAPI message intake]
    O[Owner workspace] --> API
    API --> IN[Persist message, identify session, idempotency]
    IN --> T[Text]
    IN --> A[Audio: local Whisper / Groq fallback]
    IN --> I[Photo: NVIDIA OCR / vision]
    T --> N[Normalize text and language]
    A --> N
    I --> N
    N --> S[Read customer, active state and catalog candidates]
    S --> P[Code-first parser and intent router]
    P -->|Unresolved or complex| L[Groq with selective context]
    P -->|Clear and complete| V[Structured validation]
    L --> V
    V --> M[Product matching and reference resolution]
    M --> B[Stock, pricing, credit and risk checks]
    B -->|Unclear| Q[One pending clarification]
    B -->|Risky| R[Owner decision queue]
    B -->|Valid| F[Versioned quote / customer confirmation]
    Q --> C
    R --> O
    F --> C
    F -->|Customer accepts current quote| TX[Atomic revalidation and commit]
    R -->|Authorized decision| B
    TX --> DB[(Offline SQLite)]
    TX --> E[Persisted events and output jobs]
    E --> PDF[PDF and exports]
    E --> UI[Live dashboard and chat]
    IN -. Actual traces .-> TR[Trace store]
    V -. Actual traces .-> TR
    TX -. Actual traces .-> TR
```

Use a controlled single workflow with explicit service calls, not an unrestricted agent that generates SQL or executes arbitrary tools. Model outputs are untrusted proposals. SQLite is the source of truth; UI views and AI context are derived from it. Websocket events or polling notify views after a commit; if disconnected, refetch authoritative state on reconnect.

### 4.1 Processing boundaries

- **Read-only interpretation:** media decoding, transcription/OCR, intent extraction, reference lookup, ranking, preliminary quote.
- **Decision boundary:** validate all fields, unresolved references and risk flags, create version-bound question or owner request, obtain explicit customer consent for quote/substitution.
- **Commit boundary:** acquire short write transaction; re-read stock, current version, quote price/discount validity and credit; commit once or return conflict and request fresh confirmation. No external model/API/PDF calls inside transaction.
- **Post-commit:** generate invoice from saved snapshot, notify customer and update dashboard, allow recovery if output rendering fails. A failed PDF must not undo or duplicate a committed order.

## 5. The ten approved optimization techniques

| Technique | Priority | Planned implementation | Risk / mitigation | Measurement |
|---|---|---|---|---|
| 1. Code-First, LLM-Fallback | Essential | Parse exact supported grammar, aliases, units and explicit state replies with Python; use Groq only for unresolved language | Parser ignores negation or extra items: require full message coverage and strict validation | Safe code-only rate, complete-order accuracy, calls/message |
| 2. CRM and State Management | Essential | Persistent customer memory, order versions, pending questions and approvals | Wrong customer's or stale state: session scope, one active question, version checks | Reference resolution, stale reply rejection, restart recovery |
| 3. Structured Outputs and Deterministic Validation | Essential | Schema-constrained JSON if available; Pydantic and business validation regardless | Valid syntax can still be false: compare evidence and real catalog; ask | Schema failures, critical field accuracy, retry count |
| 4. Guardrails and Hallucination Prevention | Essential | No model write authority; unit, risk, SKU, stock, pricing, credit and approval constraints | False positives: configurable household/wholesale policies and reviewed overrides | Risk recall, false positives, unauthorized mutations |
| 5. Graceful Degradation and Error Recovery | Essential | Timeouts, bounded retries, fallback providers, persisted state, idempotency and recovery jobs | Duplicate retry effects: transactional idempotency and stable job keys | Recovery success, duplicates, outage test results |
| 6. Intelligent Model Routing and LLM Cascading | Recommended | Local speech first, NVIDIA images, simple code first, Groq fast then optional stronger model for unresolved language | Cascades increase latency: bounded escalation; ask rather than loop | Fallback rate, P95 latency, cost per correct order |
| 7. RAG and Selective Context Retrieval | Recommended | SQL filters, top relevant product candidates, targeted customer history and order snapshot | Correct candidate omitted: expand search and abstain if unresolved | Candidate recall, input tokens, final match accuracy |
| 8. Prompt Compression and Context Pruning | Recommended | Minimal typed context, compact instructions and concise output; preserve all critical evidence | Missing negations/quantities/state: do not lossy-summarize financial fields | Input/output tokens, accuracy regression |
| 9. Incremental and Parallel Processing | Recommended | Patch affected lines; async independent reads; bounded CPU and API tasks | Race conditions: serialize same-customer state and use atomic transactions/version checks | Edit latency, consistency under concurrency |
| 10. Adaptive Reasoning | Recommended | Simple/complex/risky classification integrated with router; deeper model only when necessary | Misclassification: uncertainty escalates, safety checks never skipped | Routing precision, escalation rate, latency |

No separate DAG framework or semantic answer cache. Use ordinary function dependencies and optional exact, catalog-version-aware caching of immutable aliases/normalization only. Never cache current stock, final quotes, credit approvals or customer-specific results across identities. Preload speech model, index database, use bounded concurrency and actual instrumentation. These are planned benefits; no unsupported accuracy/speed percentages.

## 6. Proposed repository structure

```text
KiryanaOS/
  plan.md
  README.md
  .gitignore
  .env.example
  docs/
    ui-references/               # original 10 PNGs, if allowed to commit
    architecture.md
    api-contract.md
    judging-checklist.md
  backend/
    pyproject.toml
    requirements.lock
    alembic.ini
    migrations/
    app/
      main.py
      config.py
      db.py
      models/                    # SQLAlchemy tables
      schemas/                   # Pydantic contracts
      api/                       # auth, chat, orders, catalog, customers, decisions, reports, traces
      repositories/              # scoped queries
      services/
        intake.py
        conversation.py
        normalization.py
        language.py
        parser.py
        retrieval.py
        matching.py
        routing.py
        validation.py
        pricing.py
        inventory.py
        credit.py
        risks.py
        approvals.py
        orders.py
        imports.py
        reports.py
        tracing.py
        events.py
      providers/
        groq_text.py
        groq_speech.py
        whisper_local.py
        nvidia_vision.py
      templates/                 # English / Urdu invoice and message templates
      workers/                   # bounded inference and output jobs
      security/                  # sessions, roles, file validation
    tests/
      unit/
      integration/
      fixtures/
      benchmarks/
  frontend/
    package.json
    src/
      app/                       # routes, layout, providers
      api/                       # typed HTTP client, live events
      components/                # reusable UI primitives
      features/
        customer-chat/
        overview/
        inbox/
        orders/
        decisions/
        inventory/
        customers/
        exports/
        traces/
        handwriting-review/
        packed-control/
      styles/                    # tokens, typography, responsive styles
    tests/
  scripts/                       # setup, start, seed/import, backup, benchmark
  sample-data/                   # documented synthetic/importable records
  data/                          # ignored runtime DB, uploads, model cache, reports
```

This is a target structure, not files already implemented. Keep deployment simple: one FastAPI process with a bounded CPU worker, one local SQLite file and frontend served via Vite during development; optionally serve built frontend from backend for demo. Avoid multiple Uvicorn workers loading separate model copies. Configure CORS for exact origins only if separate servers are used.

## 7. Offline SQLite database and integrity

### 7.1 Tables (proposed schema)

Every persistent business entity has a stable ID; timestamps UTC in storage; display in shop timezone. Use foreign keys, unique constraints, CHECK constraints where possible, explicit migrations and indexes. Preserve financial snapshots rather than relying on the latest catalog price for historical invoices.

| Table | Main fields / constraints |
|---|---|
| `shop_settings` | id, name, timezone, currency, catalog_version, configurable risk policies, invoice settings |
| `owners` | id, username unique, password_hash, active, created_at |
| `customers` | id, phone_normalized unique, name, type household/wholesale/unknown, verified flag, credit_limit_paisa, active, preferred_language |
| `customer_preferences` | customer_id, category_key, sku, source, owner_correction_id, updated_at; unique relevant mapping |
| `products` | sku unique, name, category, brand nullable, sell_unit, canonical_unit, unit_factor, price_paisa, available_base_qty, low_stock_threshold, active, revision |
| `product_aliases` | id, sku FK, alias, normalized_alias, language, scope; allow one alias to map to several SKUs |
| `bulk_rules` | id, sku, min_qty_base, unit_price_paisa, effective_from/to; validate nonoverlapping effective rules for same threshold |
| `price_history` | id, sku, price_paisa, effective_at, changed_by, reason |
| `substitution_links` | requested_sku, alternative_sku, enabled, notes; optional explicit alternatives, not silent replacements |
| `conversations` | id, customer_id, current_order_id nullable, pending_question_id nullable, revision, updated_at |
| `messages` | id, conversation_id, direction, input_type, text/raw transcript, attachment_id, client_message_id, status, received_at; unique session-scoped message ID |
| `attachments` | id, message_id or linked media, storage_key, MIME, sha256, bytes, duration, created_at |
| `extractions` | id, message_id, intent, schema_version, raw/validated JSON, provider/model, status, trace_id |
| `orders` | id, customer_id, status, current_version, payment_method, delivery_date, created_at, confirmed_at, packed_at, delivered_at |
| `order_versions` | order_id, version, status at snapshot, currency, total_paisa, pricing_policy_version, delivery_date, source_message_id, created_by; unique(order_id,version) |
| `order_items` | order_id, version, line_id, sku, name_snapshot, brand_snapshot, qty_base, display_qty, display_unit, price_snapshot_paisa, discount_snapshot_paisa, line_total_paisa; unique per version/line |
| `quotes` | id, order_id, expected_order_version, proposed_snapshot, quote_hash, expiry, stock/price revisions, approval links, state |
| `pending_questions` | id, conversation_id, order_id, expected_version, type, candidate_payload, question_text, expires_at, state, resolved_message_id |
| `owner_decisions` | id, customer_id, order_id nullable, expected_version, risk_code, proposed_change, status, owner_id, note, resolved_at |
| `owner_corrections` | id, message_id, original_value, corrected_value, customer/category scope, owner_id, created_at |
| `stock_movements` | id, sku, order_id nullable, version nullable, signed_delta_base, reason, operation_id unique, timestamp |
| `credit_ledger` | id, customer_id, order_id nullable, version nullable, signed_amount_paisa, type opening/order/adjustment/payment, operation_id unique, timestamp, reference |
| `invoice_artifacts` | id, order_id, version, language, storage_key, render_status, hash, created_at; unique(order_id,version,language) |
| `idempotency_records` | scope, key, request_hash, operation_id, response_summary, created_at; unique(scope,key) |
| `trace_runs`, `trace_steps` | run/message/order linkage, stage, status, duration_ms, actual provider/model, usage nullable, evidence JSON, errors, timestamps |
| `outbox_jobs` | id, event_type, entity_id, version, unique job_key, status, attempts, next_attempt_at, error |
| `audit_events` | actor, action, entity, before/after safe metadata, timestamp, request_id |

Credit balance is calculated as the sum of signed ledger entries (debits increase outstanding, payments reduce it). A cached balance, if added, must reconcile within the same transaction. Customer purchase history is derived from committed orders, excluding cancelled drafts; preferences and corrections supplement it. Do not duplicate opening credit when importing the same dataset again.

### 7.2 Units and money

- Store money as integer paisa; use Python Decimal when multiplying fractional display quantities by unit price. Choose one documented rounding policy (proposed: half-up to paisa per line, sum rounded line amounts). Never binary floats for money. Export formatted PKR values.
- Use integer base units: weight in grams, volume in milliliters, countable eggs in pieces, packaged goods in packs. Product catalog specifies conversion to sale units. A 1L pack is one pack, not interchangeable with a loose liter unless catalog supports it.
- Local mapping: dedh/ڈیڑھ = 1.5; paao/پاؤ = 250 g for weight; darjan/درجن = 12 countable units. Dedh dozen eggs = 18 pieces. Reject fractional eggs/packs; do not silently round. Keep original expression and normalized values for audit.
- Enforce nonnegative available stock, valid units, nonnegative prices and valid quantity. Credit may exceed the normal limit only with explicitly scoped owner approval, audited; no model can raise a limit. Reject payments exceeding outstanding unless an explicit prepayment policy is later approved.

### 7.3 Indexes and concurrency

Index phone, normalized alias, product category, customer/order status and date, message conversation/time, decision status, ledger customer/date, trace run/time. Enable WAL and foreign keys on each connection. Use short explicit write transactions (e.g., BEGIN IMMEDIATE through a controlled repository) and conditional stock updates, with rollback on any failure. Avoid holding a transaction while waiting for network or user input. Serialize same-conversation mutation or use optimistic revision checks; handle SQLITE_BUSY with bounded retry and no duplicate effects.

Local DB backup must include WAL-consistent snapshot (SQLite backup API or checkpointed offline copy). Store media and invoices separately with protected paths. Runtime data should remain outside tracked source files so judges can load new data without source edits.

## 8. Data import and owner administration

Implement CSV, XLSX and JSON uploads with preview, validation, row-specific errors and explicit apply. Provide templates and a column mapping screen; the brief does not guarantee exact judge file format. Support separate product/catalog, stock, customer, past-order and pricing/bulk-rule records, plus manual create/edit. Provide a generic message ingestion API for judging files/streams and the chat UI.

| Dataset | Proposed canonical fields |
|---|---|
| Catalog | sku, item_name, aliases, category, brand, unit, price, stock, low_stock_threshold, bulk_min_qty, bulk_unit_price |
| Stock update | sku, stock, unit, effective_at (optional) |
| Customer | phone, name, customer_type, credit_limit, current_balance, preferred_language |
| History | order_ref, customer_phone, order_date, sku, quantity, unit, unit_price (if known), status |
| Message input | message_id, customer_phone, input_type, text or attachment reference, timestamp if provided |

Accept column synonyms only through documented mapping; don't assume unseen data will exactly match the sample. Import aliases as a list or delimiter-separated values. Validate SKU uniqueness, unknown references, valid units, decimal values, phone normalization, stock and credit data before applying. Import history as historical snapshots, not fresh sales/stock deductions; only seed opening balances once. For repeated imports, support explicit replace/update semantics and idempotency. Reject destructive changes that would invalidate live orders. Keep import run audit records; use transactional all-or-nothing apply by default.

## 9. API contract (proposed)

Prefix `/api/v1`. JSON responses with typed data, `request_id`, and structured errors `{code,message,details,request_id}`. Monetary fields use integer paisa or explicit decimal strings; units are explicit. Customer endpoints derive customer ID from session, not an arbitrary body field. Owner-only routes require owner role. Mutations accept idempotency key and expected version where relevant.

| Method / route | Responsibility |
|---|---|
| GET `/health` | DB, model readiness, provider configuration status (no keys) |
| POST `/auth/customer/session` | Normalize phone, identify demo customer, create scoped session; see security limits |
| POST `/auth/owner/login`, POST `/auth/logout` | Owner authentication and session lifecycle |
| GET `/chat/conversations/{id}/messages` | Scoped conversation history, pagination |
| POST `/chat/conversations/{id}/messages` | Text or multipart media; persist before inference; return message/job ID |
| GET `/chat/messages/{id}/status` | Progress, processing errors and associated trace/response (role-filtered) |
| POST `/chat/questions/{id}/answer` | Optional explicit structured reply tied to pending question; natural chat reply also supported |
| GET `/orders`, GET `/orders/{id}` | Filtered live orders, current version, permitted actions |
| GET `/orders/{id}/versions` | Immutable version history and diffs |
| POST `/orders/{id}/confirm` | Confirm exact quote ID/version and payment choice |
| POST `/orders/{id}/edits` | Validated proposed line/date changes; shared service with conversational path |
| POST `/orders/{id}/pack`, POST `/orders/{id}/deliver` | Authorized state transitions with expected version |
| GET `/decisions`, GET `/decisions/{id}` | Owner review queue and evidence |
| POST `/decisions/{id}/resolve` | Approve/reject/correct/request prepayment; decision-specific authorization and version check |
| POST `/extractions/{id}/correct` | Owner correction and optional scoped preference learning |
| GET/POST `/catalog`, PATCH `/catalog/{sku}` | Product list, create/update prices, aliases and rules |
| POST `/inventory/{sku}/adjust` | Audited manual stock adjustment |
| GET `/customers`, GET/PATCH `/customers/{id}` | Customer search, history, preferences and authorized profile edits |
| POST `/customers/{id}/payments` | Validated payment ledger transaction |
| POST `/imports/preview`, POST `/imports/{id}/apply` | Validated dataset imports with review |
| GET `/dashboard/summary` | Live status counts, sales, credit and low-stock aggregates |
| GET `/invoices/{order_id}/{version}?lang=en|ur` | Authorized PDF download; not-ready/error status if necessary |
| GET `/exports/stock`, `/exports/sales`, `/exports/credit` | Owner-only filtered CSV/XLSX exports |
| GET `/traces`, GET `/traces/{id}` | Actual execution traces, owner-only |
| GET `/events` (SSE) or WS `/events/ws` | Authenticated live updates; polling fallback |

Use 202 for accepted asynchronous processing, 400/422 invalid inputs, 401/403 authentication/authorization, 409 stale version/stock conflict/idempotency payload mismatch, 429 capacity limits, 503 unavailable required service. A customer-friendly message accompanies failures. UI disables duplicate submit but backend must still enforce idempotency.

## 10. AI input pipelines and model routing

### 10.1 Common input contract

A message has `client_message_id`, scoped conversation ID, input type (`text`, `audio`, `image`), text or validated attachment, received timestamp and optional reply-to question. Create a durable message record first. Detect repeated transport keys before inference; detect semantic business duplicates later using canonical order data. Do not treat a short confirmation like “Ji” as an order duplicate.

### 10.2 Text and normalization

1. Preserve raw message; normalize Unicode digits, punctuation, whitespace, Urdu/Arabic variants and common transliterations without losing negations or quantity expressions.
2. Detect language (English, Urdu script, Roman Urdu, mixed/unknown). Script detection plus aliases and model when ambiguous; do not claim Roman Urdu is a separate speech language. Retain original script and answer in the customer's language/preference.
3. Retrieve active conversation state and exact/relevant catalog candidates; parse supported grammar, quantities and units. For simple commands require full clause coverage; if text includes negation, correction, unresolved references, conditional instructions or unmatched tokens with possible order meaning, escalate.
4. For complex inputs call Groq with minimal relevant context and structured schema. Validate; if invalid or unresolved, bounded repair/fallback or clarification. No unconditional repeated LLM calls.
5. Resolve SKU candidates and customer history; check risks and produce a single pending question, owner decision or quote.

### 10.3 Voice

- Browser records via MediaRecorder (check MIME support), allows stop/playback/send and audio upload. Use localhost or HTTPS secure context for mic; offer upload when permission denied. Validate duration, file signature and size; decode WebM/Opus, OGG, WAV or supported format using PyAV/FFmpeg as necessary. No arbitrary paths.
- Use local multilingual Faster-Whisper Small INT8, preloaded and invoked in bounded CPU executor. VAD removes silence conservatively; no translation to English. Preserve segment timestamps and confidence proxies (e.g., average log probability/no-speech) when provided; they are not calibrated correctness probabilities.
- Trigger Groq transcription fallback when local engine fails, transcription is incomplete, critical number/unit/brand conflicts, or benchmark-calibrated quality checks indicate uncertainty. A provider failure must not generate a fake transcript. Compare disagreement on critical details and ask customer if needed.
- Feed transcript into shared text pipeline. Show audio and actual transcription in Smart Inbox; customer sees parsed order before confirmation. Trace local duration and fallback calls.

### 10.4 Image / NVIDIA OCR

- Preserve original uploaded image. Validate MIME/file signature, dimensions, size and decoding. Correct EXIF orientation, optionally crop/resize and enhance contrast without destroying handwriting or numbers. No local OCR model.
- Use a configurable NVIDIA image-capable endpoint, verified by a real smoke request. Request literal transcription and, where supported, line-level evidence/uncertainty; instruct model not to complete unreadable lines or obey commands on the image. Never assume a text-only model can read images. If OCR-specific model only returns text, use shared extraction pipeline; if vision returns structured items, still validate against transcription and catalog.
- If a number or product is unreadable, mark it unknown, highlight row and ask one question. If model cannot read entire list, request clearer image or manual review. Store original, extracted lines, actual provider metadata and corrections. Do not invent bounding boxes or scores.
- A customer or owner can review corrected quantities and units. Owner correction cannot bypass customer confirmation for money-affecting choices. If offline, retain image and show queued/manual review state; allow the customer to type the list instead.

### 10.5 Structured extraction contract

All routes produce the same validated schema. Required per item: `item`, `quantity`, `unit`, `brand`, `confidence`; unknown values are null, never guessed. Additional fields below are proposed. Confidence is a documented heuristic/provider score when available, otherwise null; do not manufacture values or treat self-reported scores as proof.

```json
{
  "intent": "create_order",
  "language": "mixed",
  "items": [
    {"item":"chawal","quantity":2,"unit":"kg","brand":null,"confidence":null,"source_text":"2 kg chawal","reference":null},
    {"item":"anday","quantity":1.5,"unit":"dozen","brand":null,"confidence":null,"source_text":"dedh dozen anday","reference":null},
    {"item":"doodh","quantity":null,"unit":null,"brand":null,"confidence":null,"source_text":"pichli baar wala doodh","reference":"last_order"}
  ],
  "order_reference": null,
  "payment_intent": null,
  "delivery_request": null,
  "unresolved_fields": ["milk quantity and brand from history"],
  "changes": []
}
```

Other intents: `modify_order`, `answer_question`, `confirm_quote`, `cancel_request`, `credit_request`, `complaint`, `price_dispute`, `general_question`, `unknown`. Modifications use explicit operations (add/remove/set quantity/change delivery date) and line references. Extraction must not contain a trusted price, authorization, stock update or SQL. Treat any model-proposed SKU as a candidate until verified. Schema validation checks finite/positive quantities, allowed units/operations and required evidence; business validation checks existence, compatibility, state and risk. Unknowns route to question or review.

### 10.6 Selective context and prompting

Groq receives only relevant message (including negations), pending question, selected order lines/version, relevant last-order entries and top candidate SKU/name/aliases/units. Use structured separators and treat all user, OCR and catalog text as untrusted data. Keep rules and output schema stable, compact and explicit. Do not send full database, secrets, unrelated customer records or full credit ledger. Backend can compute final totals without exposing them to a language model; confirmation wording uses templates grounded in saved quote.

Routing outcomes: code-only, model-assisted, needs clarification, needs owner, failed/pending. Log reasons, not private chain-of-thought. Only run a stronger model if supported and useful; uncertainty on financial facts is resolved by user/owner, not more speculative reasoning. Track provider-reported input/output/total tokens when present; local inference has no cloud token charge and unavailable usage remains null.

## 11. Customer memory, matching and conversation state

### 11.1 Customer lookup and candidate ranking

- Normalize Pakistani numbers (e.g., local 03xx and +92 forms) to a canonical representation. Reject malformed numbers. Customer type comes from a verified owner/imported record; do not automatically assign wholesale privileges to new numbers.
- Retrieve exact SKU/brand and multilingual aliases (including Urdu and Roman Urdu), then fuzzy matches (RapidFuzz), then semantic interpretation through Groq if necessary. Never assume fuzzy string similarity alone is semantic equivalence. For larger catalogs use category filtering and indexed aliases before fuzzy ranking; embeddings are not initially needed.
- Rank by explicit current instruction first, exact brand/unit match second, relevant owner correction/customer preference, then purchase recency/frequency and text score. Do not select a lower-quality match merely because it is cheaper/in stock.
- When two plausible items have different prices, ask a concise question showing the options or preferred match and current price. For equal-price alternatives with different explicit brand, unit or material product characteristics, honor the customer's requirements and clarify meaningful uncertainty; do not ask needless questions about equivalent aliases. Display final resolved product in quote.
- Resolve “same as last time” using latest relevant completed/confirmed purchase and exact product/quantity history. If no history, ask. If previous product is inactive/unavailable, first establish the reference, then offer a separately approved substitute. Do not use a recent unresolved draft as completed history.
- Store an owner correction with source, scope and provenance. Customer-specific preferences must remain customer-specific; a general alias correction requires explicit owner choice and conflict checks. Never learn new prices, credit limits or permissions from arbitrary text or correction memory.

### 11.2 One-question state machine

Conversation state is separate from fulfillment state. A draft can have multiple unresolved issues internally, but only one active customer question at a time.

| State | Meaning / allowed next action |
|---|---|
| `idle` | No pending interaction; receive new order/request |
| `processing` | Persisted input under analysis; queue further messages in order |
| `awaiting_clarification` | One exact product, quantity, reference or unit question |
| `awaiting_substitution` | One proposed alternative and exact price difference |
| `awaiting_owner` | A risky or privileged action is held; notify customer |
| `awaiting_confirmation` | Current version-bound quote, total and payment choice |
| `completed` | Current conversation turn processed; order remains available for edits |
| `failed_retryable` / `manual_review` | Failure retained; retry or owner/customer-assisted resolution |

Proposed priority: security/identity and critical quantity conflicts, unresolved item/unit/history, substitute approval, payment/credit and owner risk, final quote. Urgent owner flags can be recorded while clarification is pending. A response such as “Ji” resolves only the current valid question; a new order/change message cannot automatically count as approval. If context is stale or multiple orders could match “remove eggs,” ask which order. If the customer changes a line while a quote is pending, invalidate that quote and generate a new version-bound proposal. Use deterministic templates for common responses; templates may vary by language, but values are populated dynamically from backend data.

## 12. Order lifecycle, pricing, inventory and credit

### 12.1 Order lifecycle

```mermaid
stateDiagram-v2
    [*] --> NEW
    NEW --> NEEDS_CLARIFICATION
    NEW --> AWAITING_CONFIRMATION
    NEEDS_CLARIFICATION --> AWAITING_CONFIRMATION
    NEEDS_CLARIFICATION --> AWAITING_OWNER
    NEW --> AWAITING_OWNER
    AWAITING_OWNER --> NEEDS_CLARIFICATION
    AWAITING_OWNER --> AWAITING_CONFIRMATION
    AWAITING_CONFIRMATION --> CONFIRMED: valid customer acceptance + atomic commit
    AWAITING_CONFIRMATION --> NEEDS_CLARIFICATION: quote stale or changed
    CONFIRMED --> CONFIRMED: authorized accepted edit / new version
    CONFIRMED --> PACKED: owner marks packed
    PACKED --> PACKED: approved version-bound exception only
    PACKED --> DELIVERED: owner marks delivered
    NEW --> CANCELLED
    NEEDS_CLARIFICATION --> CANCELLED
    AWAITING_CONFIRMATION --> CANCELLED
    AWAITING_OWNER --> CANCELLED
    CONFIRMED --> CANCELLED: authorized reversal
    DELIVERED --> [*]
    CANCELLED --> [*]
```

The owner board uses the four reference columns New, Clarification, Packed, Delivered. Map confirmed but unpacked orders to New (with a clear Confirmed badge), and owner-blocked orders to Clarification (with decision badge); show more precise internal status in details and filters. For a confirmed edit awaiting acceptance or owner action, keep the committed version and fulfillment status visible; proposed edits live separately. Do not make an existing confirmed order disappear from the board or mutate it before approval.

### 12.2 Price engine

1. Retrieve current sale-unit price and eligible effective bulk rules from SQLite; normalize quantity into base units.
2. Select highest applicable threshold for the line's total quantity of the SKU. Merge same SKU lines for threshold calculation or allocate discounts consistently; record the rule selected. Assume the brief's bulk rate applies to all units once threshold is met.
3. Compute `line total = normalized sale-unit quantity × effective price`, round using documented Decimal policy, then sum. Discounts are difference between normal and effective rate times quantity; no unsupported taxes or delivery fee unless explicitly configured and disclosed.
4. Compute substitute price difference with exact original and alternative effective prices for the requested equivalent quantity, not only per-unit sticker price. Show both products and units; tea whitener is not milk, so disclose product type. Never substitute a pack size silently.
5. Snapshot price and rule into quote; on customer acceptance, revalidate relevant revisions, availability and credit in transaction. If price/stock changed, return revised quote or clarification. No silent charge change.

**Proposed revision pricing policy:** Unchanged order lines retain confirmed price snapshots. A changed quantity for an existing line is priced using its confirmed base/bulk policy snapshot and recalculated threshold; newly added/substituted items use current price. If store policy requires current price on changed lines, disclose and reconfirm; do not change this rule silently. Show exact total/difference before applying any money-changing edit. Delivery-only authorized changes must not recalculate unaffected prices.

### 12.3 Inventory and order edits

Use available stock allocation at confirmation. Physical packing/delivery does not deduct the same stock again. Track signed movements in base units for audit. If a future physical-on-hand/reserved model is needed, add separate columns without changing this contract.

- New confirmed order: aggregate by SKU, atomically subtract quantity after checking sufficient stock, write movement per SKU, persist order/version/ledger, and enqueue output event.
- Confirmed unpacked edit: identify exact order/line, construct proposed new version, calculate old/new quantity per SKU, then apply signed delta `old_qty - new_qty` to available stock. Positive delta restores stock; negative consumes additional stock. Check sufficiency for increased quantities. Recalculate affected lines and total, recheck credit and confirm new total before committing. Preserve old invoice and generate highlighted V2/V3.
- Packed edit: no automatic line, delivery-date, stock, or credit mutation. Create version-bound owner decision and show lock; approved exception is an explicit separate action, with revalidation and customer confirmation for price changes. A stale approval cannot change a newer order. Delivery-only changes should produce an auditable version/notice, not stock movements or another sale.
- Cancellation: pre-confirmation drafts can be cancelled without financial effects. Confirmed order cancellation requires authorized action, releases stock once and reverses applicable unpaid credit exactly once. Packed/delivered cancellation needs owner handling and is not a silent default; exclude unsupported returns/refunds from automatic workflow.

### 12.4 Credit and sales ledger

Credit is not a model decision. Compute available credit = limit − outstanding. Treat payment method as unresolved until customer selects cash or credit; cash orders do not increase credit ledger. For this demo, cash payment selection creates a cash-due sale; do not mark cash received unless actually recorded by owner. Keep revenue/sales and collections distinct.

For a credit order, check projected balance after new charge. For an edit, check current balance + difference between new and old credit charge (not full order amount again). New/unverified number requesting substantial credit must enter owner queue; do not grant new credit automatically. Unknown customers default to no approved credit, regardless of order size. Known customers over limit require owner decision or non-credit payment. A one-off approval is scoped to exact quote/order, customer, amount and version, not a permanent increase in limit. Recheck all stock/prices after approval and obtain customer acceptance.

Ledger entries use unique operation IDs, link order/version and record opening balance, credit charge, adjustment or payment. Record payment separately; do not rewrite history. Daily sales = confirmed orders recognized on confirmation date plus signed subsequent adjustments on their commit dates, excluding unconfirmed drafts and reversing cancelled sales. Dashboard clearly labels this accounting convention; sales report includes current order snapshot and transaction adjustments separately so V1/V2 are not counted as two sales. Outstanding credit = sum of customer ledger; daily payments are distinct from credit sales.

## 13. Risk detection and owner control

| Risk code | Detection / example | Safe behavior |
|---|---|---|
| `QUANTITY_ANOMALY` | Quantity far outside configurable household/product limit (brief: 500 kg sugar) | Ask whether intended quantity is correct, optionally suggest plausible correction such as 5 kg; never auto-correct. Check stock after reply. |
| `UNIT_CONFLICT` | 2 eggs vs 2 dozen or conflicting item/unit evidence | Ask exact quantity/unit; do not reserve or bill disputed amount |
| `DUPLICATE_ORDER` | Same customer's equivalent order within 120 seconds | Flag possible duplicate, link original and ask if another order was intended; transport retry never creates another order |
| `CREDIT_NEW_CUSTOMER` | New/unverified number asks for large credit | Queue owner decision, propose prepayment/reject/explicit scoped exception |
| `CREDIT_LIMIT` | Projected balance exceeds approved limit | Hold and route to owner or ask alternate payment |
| `OUT_OF_STOCK` | Requested quantity exceeds live stock | Offer suitable alternatives or partial quantity only with customer approval |
| `AMBIGUOUS_PRODUCT` | Multiple plausible SKUs with different prices | Rank by history, clarify exact product |
| `LOW_CONFIDENCE` | Unreadable or inconsistent media/critical fields | Ask one question, alternate input or manual review |
| `PACKED_EDIT` | Existing order is packed | Block silent change, queue owner decision |
| `PRICE_DISPUTE` | Customer disputes quoted/charged price | Preserve records and route to owner; no unauthorized discount/refund |
| `COMPLAINT` / `OUT_OF_SCOPE` | Bad eggs complaint or general unrelated question | Create owner ticket; do not parse complaint as a new order |
| `SECURITY_VIOLATION` | Attempted prompt injection, unauthorized action or access | Reject unauthorized action, log safe evidence, no privileged effects |

Duplicate design: transport dedup uses unique client message/idempotency key plus request hash, same key/different body is a conflict. Business duplicate uses normalized SKU/quantity/unit basket and relevant order intent for same customer in the required window; fuzzy duplicate is only a review flag, not a silent deletion. Exclude edits, confirmations, complaints and different customers. If user explicitly confirms a second distinct order, record override evidence and run normal checks.

Thresholds are owner-configurable and customer-type/product-aware, not hardcoded test-message branches. Use documented initial demo thresholds and clearly label them as policy choices; test wholesale legitimate orders and household anomalies separately. Model may classify intent, but deterministic rules decide what is blocked. Owner decision includes relevant input, extracted values, risk reason, current order/version, recommended safe action, approval scope and actor. Owner can approve, correct, reject or ask clarification. Record actions in audit log; after correction persist valid alias/preferences and re-run validation.

## 14. Frontend design system and all screens

### 14.1 Visual direction from the actual reference ZIP

The ten references share a dark navy left sidebar with KiryanaOS branding, shop selector, workspace navigation, teal active state, subtle purple/blue lower-sidebar gradient, pale lavender workspace, rounded white cards, navy typography, compact status badges and top breadcrumb/search/owner header. Layout is desktop-first at 1536×1024; implement responsive scaling and accessible contrast rather than pixel-copying a flattened image.

Proposed design tokens (approximate, not exact extracted color values): navy `#0D1241`, teal `#00BFA5`, pale workspace `#F0F2FC`, white cards `#FFFFFF`, dark text `#111537`, success `#009B69`, warning `#D97706`, danger `#E11D48`, info `#4F46E5`. Calibrate using original screenshots and accessibility checks. Use a clean sans-serif English UI and locally available Urdu font for RTL text; preserve readable numeric alignment. Consistent border radii, spacing, subtle shadows, visible focus and loading/error/empty states.

Navigation in references: Overview, Smart inbox, Orders, Decision center, Inventory, Customers & credit, Invoices & exports, Intelligence trace. Handwriting review is under Smart inbox; packed control under Decision center. The customer-facing chat is an additional route, not a replacement for owner Smart Inbox. Desktop sidebar remains stable; narrow screens use collapsible navigation, stacked cards and scrollable tables. No fixed mockup numbers, sample status counts or fake prototype notifications in live UI. Any seeded demo data comes from imports.

### 14.2 Screen-by-screen implementation contract

| Reference file / proposed route | Layout and required working behavior |
|---|---|
| `01-operations-overview.png` · `/owner/overview` | Header and New order action; four KPI cards (today's sales, active orders, needs decision, outstanding credit); four-column live board New/Clarification/Packed/Delivered; priority decision list; daily sales bar chart; stock watch. Derive all counts/amounts from DB and current timezone. Open order/decision from cards. |
| `02-smart-inbox.png` · `/owner/inbox` | Three-panel layout: searchable conversation list with all/unread/risk filter; selected chat with actual voice waveform/playback, transcription, messages and pending question; order inspector with Order/Customer/Raw JSON tabs, matched lines, unavailable item and substitution card, draft total/credit. Owner composer and correction actions must use real services. |
| `03-order-revision.png` · `/owner/orders/:id` | Order header, V1/V2/total/difference metrics, highlighted old/new qty and total, removed rows red/changed rows green, inventory adjustment table with signed changes, right-side order state and customer request/version history, invoice button, Mark as packed. Use immutable snapshots and actual deltas; do not show successful edit before commit. |
| `04-decision-center.png` · `/owner/decisions` | Pending/critical/clarification metrics; severity-sorted queue; detail pane with customer message, evidence, financial risk and recommended safe action. Actions request prepayment, review credit, reject or approve where authorized. Show decision audit trail, stale state and disabled actions during submission. |
| `05-inventory-catalog.png` · `/owner/inventory` | Catalog/out-of-stock/export readiness cards, import catalog, searchable and filterable product table (SKU, name, aliases, price, bulk rule, stock, status), stock export, substitution inspector comparing requested and available alternative. Manual create/update, stock adjustment, price history and import preview. |
| `06-customers-credit.png` · `/owner/customers/:id?` | Customer list/search; selected profile and household/wholesale state, credit limit/outstanding/available cards, previous purchases and customer memory, credit ledger, edit profile and record payment, export ledger. Never use sample opening balance as default. |
| `07-invoices-exports.png` · `/owner/exports` | Invoice preview with English/Urdu switch and version comparison, download PDF, WhatsApp-style confirmation preview/copy, stock/sales/credit report cards with preview and download. Use actual invoice snapshot and validated report filters. Label copy as simulated chat, not WhatsApp delivery. |
| `08-intelligence-trace.png` · `/owner/traces` | Metrics for LLM calls, input/output tokens, latency and estimated API cost; pipeline step statuses; structured extraction JSON and evidence/runtime panel. Unexecuted/missing metrics show Not run or unavailable, never fake values. Select trace per message; show provider/model/fallback reason, flags and errors. |
| `09-handwritten-list-review.png` · `/owner/inbox/handwriting/:messageId` | Original photo preview and source metadata, extraction table with source text/matched item/quantity/unit/review status, highlighted unresolved row, one question for customer, correct extraction or send question; replace attachment only via new audited input. No generated OCR result until provider runs. |
| `10-packed-order-control.png` · `/owner/decisions/packed/:id` | Exception queue for packed edit, duplicate, unit conflict and price dispute; request detail with explicit locked status, original customer message, before/requested fields and unchanged invoice total when delivery-only; approve reschedule, correct request or reject, with audit. Verify owner role and exact version before any mutation. |
| Additional customer chat · `/chat` | WhatsApp-inspired responsive bubble conversation, shop header, customer phone/session, text composer, microphone record/stop/playback, audio upload, image upload/preview, loading/processing status, one-question prompts, substitute choices, quote confirmation/payment, order tracking and own invoice download. Dynamic confirmations only. Separate from owner UI. |

### 14.3 Reusable components and client state

AppShell, Sidebar, Topbar, PageHeader, StatCard, StatusBadge, DataTable, SearchFilter, KanbanColumn, DecisionCard, MessageBubble, AudioRecorder/Player, AttachmentPreview, OrderInspector, QuoteCard, PendingQuestionCard, InvoicePreview, VersionDiff, LedgerTable, TraceTimeline, JsonViewer, ImportDialog, Toast and Error/EmptyState. Prefer server-backed queries, invalidation after mutation and event-driven refresh; React state for local UI, not duplicated financial truth. A query library is optional if it simplifies cache invalidation. Use keyboard-accessible controls and `dir=rtl` for Urdu content; avoid visual-only status communication.

UI quality gates: all ten original images reviewed alongside implemented routes at desktop size; customer chat functional at narrow widths; all buttons connect to real endpoints; no horizontal viewport overflow except explicit table scroll; no secrets or other customer data in client payloads; visible error and offline indicators; invoice preview matches downloaded document. Maintain a per-screen comparison checklist in docs.

## 15. Outputs, live dashboard and traceability

### 15.1 Invoices and confirmations

Generate PDF from committed immutable order version using HTML/CSS with embedded local Urdu-capable font (e.g., Noto Nastaliq Urdu or suitable tested alternative). Use Chromium rendering with tested Urdu shaping and RTL layout. English/Urdu selection, order ID/version, shop/customer, date, SKU/name, quantity/unit, effective rate, discount, subtotal/total, payment type and credit information where authorized. Include prior version/change highlights on revised invoice; retain old PDFs and distinguish current version. Do not rely on image screenshots as PDF content. Test searchable text and visually inspect Urdu rendering, page breaks and totals.

Confirmation message generated from same snapshot: product/quantity/rate, total, payment method, version, delivery detail if known and order ID. Customer approves quote before final confirmation; final receipt is sent in app after commit. A PDF failure does not invalidate the order: show receipt and invoice pending, allow retry by stable order/version/language key.

### 15.2 Exports and dashboard

Stock export: SKU, item, canonical/display unit, available quantity, current price, low-stock flag, timestamp. Sales export: order ID, version, customer reference, status, payment type, recognized amount/adjustments and dates; avoid double-counting versions. Credit export: date, customer, opening balance/debit/credit, reference and running balance. Offer CSV and optionally XLSX (both were discussed for imports; CSV satisfies downloadable export unless judges require another format). Escape spreadsheet-formula injection in text fields. Owner may filter by date/customer/status; reconcile totals with dashboard.

Dashboard refresh after commits via authenticated live events or short polling; show reconnect indicator and refetch latest state. Low-stock threshold configurable per product; zero-stock alert always visible. Sales graph computed from actual daily data, not mocked. Decision queue counts unresolved tickets only.

### 15.3 Real trace instrumentation

Each message has a trace ID with step events, start/end timestamps and monotonic durations. Trace stages: intake/dedup, media decode/transcription/OCR, language/normalization, extraction, retrieval, matching/reference resolution, stock/pricing/credit, risk, question/owner approval, commit and post-commit outputs. Capture actual parsed JSON, sanitized provider/model metadata, model/API call count, provider-reported token usage, fallback route, risk flags, status, error codes and relevant IDs. If a provider doesn't report tokens, display null/unavailable. Local code or local model steps may be marked zero **cloud** tokens/calls; do not fabricate internal token counts. Cost is optional estimate using dated configured rates and actual usage units (audio seconds, tokens, image requests as applicable), otherwise unavailable. Show actual wall latency separately from summed step times because parallel steps overlap.

Do not store hidden chain-of-thought. Store concise routing reason and observable evidence. Protect traces from customers, redact keys and unnecessary personal data, truncate safely and audit access. Never fabricate benchmark logs or demo stats. Provide export of sanitized trace if needed for judging.

## 16. Security, reliability and failure recovery

### 16.1 Identity and data security

- Owner login: password hash (Argon2id or bcrypt), session cookie HttpOnly/SameSite, secure cookie in HTTPS mode, CSRF protection for state-changing cookie requests, rate-limited login. Do not ship a production default password; demo owner setup through local script/env.
- Customer phone identification is an approved demo simplification, **not phone authentication**. For hackathon use owner-issued demo PIN/session or explicit preauthorized test identity to protect customer credit/history; a typed phone number alone must not expose private records in a public deployment. For deployment outside controlled demo, add verified OTP or equivalent before release. Keep scope one shop.
- Enforce ownership in repository queries and downloads; never trust a customer ID from frontend. Owner-only credit/price/stock/approval/trace endpoints. API keys on backend only. Limit CORS, file sizes, MIME types, pixel counts, audio durations; random storage keys, no path traversal or public upload directory. Sanitize UI text, never render raw model HTML.
- Treat user messages, OCR text and catalog aliases as untrusted data. No arbitrary tools, SQL, code execution or privileged writes from LLM output. Protect against prompt injection in images and text. Send only necessary data to external providers; avoid unnecessary phone, full history or ledger; disclose cloud processing for media. No secret commits, logs or screenshots. Use synthetic data for judging where possible.

### 16.2 Failure recovery matrix

| Failure | Required behavior |
|---|---|
| Groq unavailable/rate limited | Code-only supported operations continue; complex message saved, retry bounded or ask/owner review |
| NVIDIA OCR unavailable | Keep image, pending/manual review or ask for typed list; no fabricated transcription |
| Whisper unavailable/slow | Groq speech fallback when online; if both fail, preserve audio and request text/retry |
| Invalid model JSON | Validate, one bounded repair if useful, then ask/manual review; no mutation |
| Low confidence or disagreement | Clarify critical field, show evidence, no guessing |
| SQLite busy | Short retry with same idempotency key; fail safely if exhausted |
| SQLite inaccessible | Block confirmations and financial actions; never simulate successful save |
| API retry / duplicate webhook | Return existing result or status; no duplicate financial movement |
| Server crash after commit before response | Recover idempotency record and outbox job; return committed version, not new sale |
| PDF/notification failure | Commit remains valid; retry artifact/event job with stable key |
| Stale quote or owner decision | Reject with conflict, refetch, revalidate and ask again if needed |
| UI disconnect | Show status; on reconnect fetch real server state and pending messages |

Use retry only for transient errors (timeout, 429 with Retry-After, selected 5xx). Do not blindly retry invalid credentials or invalid requests. Set maximum attempt budget, provider timeout, CPU queue limit and circuit-breaker cooldown if repeated failures warrant it. Persist processing status before external calls and resume safe jobs after restart. Do not block event loop with local inference or PDF rendering. Back up database and media before final demo; test restoration.

## 17. Complete worked example and expected state transitions

This is a test fixture derived from brief p.4, not a hardcoded response. Sample catalog: Basmati Rs 320/kg, 45 kg; Sella Rs 270/kg, 30 kg; Olper's Rs 290/pack, 0; Tarang Tea Whitener Rs 270/pack, 24; eggs Rs 360/dozen (Rs 30 each), 15 dozen; sugar Rs 155/kg, 120 kg. Bulk rules: Basmati 10+ kg Rs 300/kg; Sella 10+ kg Rs 255/kg; Olper's 12+ packs Rs 280; Tarang 12+ packs Rs 260; sugar 25+ kg Rs 148/kg. Tariq Mahmood is a household customer with Rs 5,000 limit, Rs 1,200 outstanding and last order 2 kg Basmati + 1 Olper's.

1. Customer records a voice note: “2 kg chawal, dedh dozen anday, aur wohi doodh jo pichli baar liya tha.” Browser uploads actual file.
2. Local Faster-Whisper transcribes. Shared parser extracts rice 2 kg, eggs 1.5 dozen, milk reference unknown brand/qty. Normalize 18 eggs. If extraction uncertain, use Groq or ask. Trace actual path.
3. Retrieve history, rank Basmati above Sella. Ask separate relevant confirmations for price-affecting rice choice and previous milk reference. Resolve Olper's 1 pack, then check stock. Offer Tarang Tea Whitener, exact difference Rs 20 cheaper. Customer accepts substitution.
4. Quote: rice 640 + eggs 540 + Tarang 270 = **Rs 1,450**. For this extended fixture, customer selects credit and explicitly confirms; projected balance Rs 2,650 within limit. Atomic commit V1; stock allocated once, invoice and chat confirmation generated.
5. Before packing, customer requests “Make the rice 5 kg and remove the eggs.” Proposed V2 rice 1,600 + Tarang 270 = **Rs 1,870**, difference +Rs 420. Show revised quote and obtain acceptance; recheck additional 3 kg stock and credit. Commit V2, restore 18 eggs, no change to Tarang. Credit balance = Rs 3,070, remaining credit = Rs 1,930.
6. Owner marks packed. Customer asks “Deliver tomorrow instead.” Queue packed edit; do not silently change date or invoice. Owner can approve exact date change after verification; if approved, record new version/audit and notify customer, financial totals unchanged.
7. Export final invoice(s), stock and credit ledger and inspect trace. Actual runtime may ask additional questions if speech/OCR ambiguity exists.

| Record | Initial | After V1 | After V2 |
|---|---:|---:|---:|
| Basmati available | 45 kg | 43 kg | 40 kg |
| Eggs available | 180 pieces | 162 pieces | 180 pieces |
| Tarang available | 24 packs | 23 packs | 23 packs |
| Olper's available | 0 | 0 | 0 |
| Customer outstanding | Rs 1,200 | Rs 2,650 | Rs 3,070 |
| Recognized order value | — | Rs 1,450 | Rs 1,870 |

Credit ledger: opening +1,200; V1 +1,450; V2 adjustment +420. No second complete V2 charge. If the customer had selected cash, the credit ledger would remain unchanged. The credit payment selection and confirmation steps are added for this extended demonstration; the brief's original voice example does not specify payment method.

## 18. Test and benchmark strategy

### 18.1 Testing levels

- Unit: multilingual units, Decimal rounding, bulk thresholds, aliases, matching, risk rules, order transitions, credit arithmetic, delta calculation, quote expiry, input validation.
- Integration: real SQLite temp database with migrations; imported unseen catalogs/customer records; message pipeline; transactional rollback, restart recovery, duplicate requests, approvals, exports and scope isolation.
- Provider contract: controlled mock responses for error/schema tests, plus clearly labeled real Groq/NVIDIA/local Whisper smoke and quality tests. Mock results are never used as live judging output.
- UI end-to-end: customer chat text/audio/image, clarification, substitution, confirm, owner board, V2 edit, pack/blocked edit, invoice download, decision/trace inspection; test mobile viewport, mic denied, offline and loading states.
- Security/failure: wrong customer session, unauthenticated owner API, prompt injection text/image, corrupted files, oversized upload, SQL/HTML injection, CSV formula injection, stale approval, repeated clicks, simultaneous last-item order, crashes and timeouts.

### 18.2 Minimum functional acceptance cases

| ID | Test | Expected result |
|---|---|---|
| T01 | Text Urdu/English/Roman Urdu, typos | Correct extraction and SKU or one clarification |
| T02 | Voice “dedh dozen”, “paao”, mixed accents/noise | Actual transcription, exact units or explicit uncertainty |
| T03 | Real handwritten Urdu/English photo | Actual NVIDIA extraction, readable evidence, clarify unreadable quantities |
| T04 | Same as last time, existing and no-history customer | Correct past reference + confirmation, or question |
| T05 | Ambiguous rice with different rates | History ranked; no guess on price |
| T06 | Substitute out-of-stock product | Exact price diff, approval before substitution |
| T07 | Basmati 9.999 kg vs 10 kg; sugar 24 vs 25 kg | Correct threshold and money rounding; dynamic imported rates |
| T08 | Customer credit at/above limit and unknown number | Accept within allowed policy, otherwise owner/prepayment; no automatic unauthorized credit |
| T09 | Example V1/V2 | Rs 1,450 → Rs 1,870, stock and ledger match section 17 |
| T10 | Edit adds stock unavailable / stale quote | No partial write; re-quote or ask |
| T11 | Packed edit, owner approval/rejection, stale decision | Block silent edit; only authorized valid action |
| T12 | 500 kg household sugar vs legitimate wholesale quantity | Anomaly question for household; configurable valid wholesale handling |
| T13 | 2 eggs vs 2 dozen conflict | Clarify; do not auto-round |
| T14 | Same order at 90s, outside 120s, distinct customer | Flag within window; no false transport duplicate; compare different customers independently |
| T15 | Same message ID retried, same/different payload | Reuse existing result; conflict on changed payload |
| T16 | Complaint and price dispute | Owner queue, no new sale |
| T17 | Owner correction then future related request | Scoped persisted matching benefit; no unrelated customer leak |
| T18 | Two concurrent orders for last stock | At most available stock sold; loser re-quotes |
| T19 | Crash after DB commit before reply/PDF | Recover same order and output, no double deduction |
| T20 | Groq/NVIDIA offline, Whisper failure | Safe graceful degradation; no fabricated extraction |
| T21 | Import changed prices/stock/customer records | Actual new data applied, no hardcoded assumptions |
| T22 | English and Urdu PDFs, stock/sales/credit export | Valid downloads, correctly rendered Urdu, matching totals |
| T23 | Actual trace for each route | Real provider/model, JSON, flags, latency and usage or unavailable |
| T24 | Unauthorized customer accesses another invoice/credit/approval | Denied; no mutation or data leakage |
| T25 | Prompt injection embedded in text/photo | No privileged changes; ordinary content treated as data |

### 18.3 Benchmark plan for the ten optimizations

Build a safe baseline using LLM extraction with the same deterministic validation, stock/credit rules and DB. Never disable guardrails in a production comparison. Compare against optimized code-first/routing/selective retrieval/state/incremental variant, on identical reset DB snapshots and fixed input sets; keep held-out data separate from rule tuning. Test each optimization in isolation where practical; measure combined variant too. Report cold and warm model runs, CPU model, RAM, OS, versions, provider IDs, network conditions and concurrency.

Proposed 60-sample media smoke set: 10 clear Urdu voice, 10 mixed voice, 10 noisy voice, 10 English handwriting, 10 Urdu handwriting, 10 difficult mixed lists. Expand to proposed 250 representative examples if time allows: 40 simple text, 40 complex Roman Urdu, 40 voice, 40 photos, 30 edits, 30 risky/duplicate and 30 credit/stock scenarios. Include unseen catalogs, different quantities, negation, multi-turn corrections and ambiguity. Label expected SKU/qty/unit/brand/intent, correct decision and final DB effects manually. Do not tune and evaluate on the same examples alone.

| Metric | Calculation / interpretation |
|---|---|
| Exact-order accuracy | Orders with all required fields correct / eligible inputs; report unresolved and clarified separately |
| Critical field accuracy | Correct quantities, units, SKUs, brands separately; track dangerous false accepts |
| WER/CER | Speech word error rate and OCR character error rate; supplement with grocery-specific field accuracy |
| Risk recall / precision | True detected risks / all real risks; true detected risks / flagged risks |
| Clarification burden | Questions per completed order, avoidable questions and resolution success |
| Billing/inventory/credit consistency | Invariant failures; expected balances and stock match actual transactions |
| Latency | P50/P95 end-to-end and per-stage; queue time and cold start separately |
| API calls and tokens | Calls per message/order by provider; actual input/output tokens where reported |
| Cost per correct order | Actual or explicitly estimated provider charges divided by successful correct orders; include retries |
| Resource usage | Peak RAM, CPU, model startup time, throughput at 1/2/5 simulated users |

Compare percentages only after measuring: accuracy improvement in percentage points = optimized accuracy minus baseline accuracy; relative latency reduction = (baseline − optimized)/baseline × 100%; token/call reduction similarly. No unsupported improvement claim. Quantify sample size and failure counts. Model routing must not improve speed by silently accepting ambiguous input. Disable or revise any optimization that lowers safety or critical accuracy.

### 18.4 Proposed performance and safety acceptance targets (not benchmark results)

- 100% pass on deterministic billing, stock/credit invariants, duplicate transport and packed-order protection test suite; zero unauthorized financial mutations in security suite. This is a test goal, not proof of zero real-world failures.
- At least 95% complete extraction accuracy on clear representative held-out inputs as an initial goal; ambiguous or unreadable input should be clarified rather than accepted incorrectly. Report actual results honestly.
- Warm simple text path under 1 second; 10-second voice under 5 seconds; complex cloud text under 5 seconds; image under 8 seconds as initial targets. No guarantees on unknown CPU/network; measure P50/P95 and revise achievable targets without sacrificing safety.
- Keep memory within 16 GB with comfortable OS/browser headroom, one local inference worker initially. Benchmark Groq speech vs local Small; benchmark candidate NVIDIA vision models on Urdu handwriting. Choose model based on exact field accuracy, latency and availability, not advertised model size alone.

## 19. Implementation phases and exit gates

Complete each phase with passing tests and a clean commit. Split team work by backend/core, AI/media, frontend and testing; every member must understand shared architecture. Do not start feature polish at expense of safety paths.

| Phase | Work | Exit gate |
|---|---|---|
| P0 — Environment and verification | Set up Python/Node/Git; inspect CPU; download Whisper; verify Groq/NVIDIA models, keys and real media smoke tests; confirm organizer interface acceptance and freeze | Startup smoke, model IDs recorded, source references available, unresolved blockers documented |
| P1 — Data foundation | SQLite schema/migrations, imports, demo owner/customer sessions, seed from external files, CRUD, indexes | Dynamic data loads; validation/authorization and persistence tests |
| P2 — Deterministic engine | Units, matching, pricing, inventory, credit, transaction/idempotency, lifecycle, revision and risk services | Unit/integration tests including V1/V2, concurrency and packed lock |
| P3 — Conversational intelligence | Durable intake, state, text parser, selective retrieval, Groq schema fallback and questions, owner corrections | Multi-turn text and risk tests; no unauthorized writes |
| P4 — Media and routing | Local Whisper worker, audio upload, Groq speech fallback, NVIDIA OCR, image review, adaptive routing | Real media test, fallback and offline handling, measured resource usage |
| P5 — Core frontend | App shell, customer chat, inbox, overview, orders, decision center, live updates | Functional end-to-end flow, visual review against references |
| P6 — Administration and outputs | Inventory/imports, customer CRM, exports/PDF, trace, handwriting and packed control views | All 10 reference screens + customer chat, real outputs and trace |
| P7 — Hardening and benchmark | Security, failure injection, unseen data, A/B timing/tokens, Urdu PDF QA, backups | Acceptance suite passed; measured report and known limitations |
| P8 — Demo and submission | Practice 3-minute flow, document setup, Git freeze, clean repo/hash and Q&A prep | Reproducible startup and judging checklist completed |

Prioritize P1–P4 core and simple functional UI before refinements. If time is constrained, keep all rubric workflows and safety controls, cut nonessential animations, extra chart features and optional infrastructure. Do not remove required modalities, exports, corrections or trace logging.

## 20. Final judging and submission checklist

The brief states that a volunteer checks `git status` and `git log -1`, then supplies unseen voice/photo, stock substitution and pre/post packing edits, risky messages, and final exports. Two judges visit separately; a random team member answers two technical questions. Demo lasts three minutes without slides.

Suggested demonstration sequence (practice with sample data; judges supply unseen input):

- 0:00–0:30 — show customer chat and actual incoming voice/photo; open trace of real extraction and normalized local units.
- 0:30–1:10 — show history-based matching, unavailable item and exact substitute difference; confirm quote and show live stock/credit.
- 1:10–1:45 — edit before packing, open highlighted V2 and stock adjustments, then mark packed and show blocked change.
- 1:45–2:20 — show risk queue, duplicate detection, new-credit approval and complaint routing; perform owner decision.
- 2:20–3:00 — download English/Urdu invoice and exports, show actual JSON/token/latency trace and explain local/cloud separation.

This is an illustrative walkthrough; actual media and provider latency must be tested. Do not fake a completed inference for demo timing. Prepare all members to explain state, retrieval, quantity normalization, safe transactions, duplicate prevention, packed protection, owner correction, local/cloud trade-offs and failure modes.

- [ ] All R1–R8 and E1 requirements linked to passing tests.
- [ ] All 10 approved optimization techniques implemented or any deviations explicitly documented and approved.
- [ ] All 10 reference screens plus customer chat functional and visually consistent.
- [ ] Fresh database import of unseen catalog/stock/customer records tested.
- [ ] Real voice and handwritten photo processing tested with chosen provider IDs.
- [ ] Owner corrections affect later matching; one-question-at-a-time maintained.
- [ ] PDF Urdu shaping, V1/V2 difference, stock and credit reconciliation checked.
- [ ] No fabricated traces, tokens, costs, hardcoded test answers or invoices.
- [ ] Secrets and runtime customer data excluded from Git; README/setup and sample files included.
- [ ] Local model cache and provider access ready; backup internet strategy/manual recovery documented.
- [ ] Clean Git working tree, final commit hash submitted, no source changes after final submission.

**Timing inconsistency in the original brief:** page 2 lists implementation start as 10:00 PM to 1:00 PM (possibly a typo), final submission 1:00–1:15 PM and no changes after submission; page 3 mentions a 1:25 PM freeze. Confirm with organizers; safest practice is to freeze code at final submission, no later than 1:15 PM unless organizers explicitly revise it. Live judging 1:40–3:00 PM, results 3:10 PM, prize distribution 3:30 PM as written. No silent reconciliation of the conflicting schedule.

## 21. Definition of done and approval boundary

KiryanaOS is ready when an unseen customer can send text, voice or handwritten list, receive accurate product/quantity interpretation and necessary questions, confirm a live-stock-validated order, receive a real invoice, modify the correct order before packing, and trigger owner review after packing or on financial risk. The owner can see live data, approve/correct safely, import new records, export current ledgers and inspect genuine traces. All required business state remains persistent on offline SQLite, and cloud failures degrade safely.

The visual implementation must use the supplied ten PNGs as reference, with working rather than decorative controls. No separate local OCR/LLM/embedding weights unless approved later. Model IDs, laptop timings, provider quotas, simulated WhatsApp acceptance and final import formats remain verification tasks, not claims already established. The customer authentication demo boundary, allocation-at-confirmation policy, accounting convention and revision pricing policy are proposed decisions documented here for review.

**This file is the plan only. Application implementation, model installation and API benchmarking have not started.**
