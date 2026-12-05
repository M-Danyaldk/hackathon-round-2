# Implementation and verification status

This document separates implemented features from tests actually run. All eight brief feature categories have source paths; the full 25-case acceptance contract in `plan.md` is not claimed passed. This build has not been validated with the team's credentials, CPU or unseen judging data.

The optional local Baileys bridge now adds owner-dashboard pairing, opted-in list messaging, recipient checks, and inbound order messages. The web chat remains available. Automated checks use simulated WhatsApp events; a live paired account and a test recipient are required for final delivery verification.

## Functional coverage

| Requirement | Implementation | Verification |
|---|---|---|
| Text, voice, handwritten photo | Chat composer, local CPU Whisper, Groq fallback, NVIDIA vision, typed extraction | Text passed; image HTTP adapter tested using mocked transport; real speech/handwriting pending |
| Customer memory and matching | Persistent history, preference ranking, aliases, fuzzy candidates, selective LLM fallback, confirmation | Sample history and correction ranking passed; broad multilingual accuracy pending |
| Live stock/pricing/credit | Decimal/paisa, bulk thresholds, substitute approvals, revalidation at commit, credit scope | Sample, changed price, last-stock race and new-credit tests passed |
| Edits | Version snapshots, stock and credit deltas, packed decisions, cancellation path | Sample revision and packed approval/cancellation passed |
| Risk | Quantity, unit, duplicate, suspicious credit, complaints, injection, disputes and out-of-scope | Covered subset tested; more language variants required |
| Dashboard | Ten owner views, WhatsApp and customer chat with API-backed polling | Production build passed; desktop dashboard, mobile navigation and checkout passed in Edge |
| Exports | English/Urdu PDF, confirmations, stock/sales/credit CSV | PDF byte signatures and CSV downloads passed; visual Urdu invoice QA pending |
| Traces | Real stage records, timings, extracted JSON, risk flags, provider usage, no synthetic runtime metrics | Actual local traces and mocked provider transport asserted |

## Ten optimization techniques

1. Code-first full-pattern parser, LLM fallback; 2. persistent customer CRM/state; 3. typed Pydantic output + deterministic validation; 4. guarded transactions/owner scopes; 5. safe error handling, bounded provider retries, interrupted-message recovery; 6. configurable Groq cascade and local/cloud speech routing; 7. selective SQL-based context and ranked aliases; 8. compact candidate/context prompts; 9. incremental line delta processing and bounded independent context/catalog reads; 10. adaptive routing by parse success/ambiguity. No performance percentages are claimed. Real CPU/internet benchmarks and held-out evaluations are still needed.

## Implementation decisions / differences from plan

- Uses Python's built-in `sqlite3` with explicit transactions instead of SQLAlchemy/Alembic, and a compact schema with JSON-backed immutable snapshots/questions instead of all proposed individual tables. Initial schema creation is automatic, but schema migrations are not implemented; do not upgrade a populated database without backup/migration review.
- Frontend uses React JavaScript (`createElement`) + Vite rather than TypeScript and uses hash-based routing and periodic polling rather than React Router/SSE. There are ten navigable reference-inspired screens and a separate chat. The designs were visually inspected, but exact pixel fidelity, browser rendering and responsive behavior are not independently verified.
- Chat processing persists input and uses bounded workers, then returns after inference (not an asynchronous 202 job queue). Restart marks interrupted requests failed; customer can resend. PDF is generated on demand with versioned local cache and retry, rather than durable outbox. No automatic job retries after restart. API paths are implemented in FastAPI OpenAPI docs; chat confirmation and edits share the conversation engine, rather than separate proposed quote/edit endpoints.
- Uses a configurable hosted NVIDIA multimodal transcription adapter, not a dedicated OCR API endpoint. Model choice, rate limits, account access and exact provider support must be checked. The sample vision model and Groq model IDs were chosen from public provider docs; no keys were available for verification. Local Faster-Whisper is not installed in this build environment. The ZIP contains code and setup scripts, not downloaded weights.
- CSV stock/sales/credit exports are included; XLSX/CSV/JSON imports support column mapping. Bulk rules use one tier per SKU; arbitrary multi-tier/time-window pricing and complete history of all pricing policies are not implemented. Prices are current per catalog update, unaffected edited lines retain their old snapshot. Stock updates are explicit. Owner payment records are credit repayments, not a full cash register or refund system.
- Phone-only sign-in is demo-only, with scoped bearer sessions, owner credentials read from environment and server-side checks. It is not proof of phone ownership. No OTP, production authentication, public deployment hardening, rate limiter or encrypted database. Do not expose the app to public traffic or real customer records. Use a strong local owner password and protect `.env` and local data. Use single process and no Python `-O`.
- Language detection and local reply templates are lightweight, not fully localized for every risk/error/approval. Complex or unresolved language uses Groq or asks for clarification; many safety replies remain English. Product matching is fuzzy/alias based with Groq semantic extraction; no separate embedding model. The parser is intentionally conservative; a clear final quote is always shown before a financial commit. A model can still make extraction errors and needs user confirmation.
- Quantity anomaly thresholds are sample policies in catalog files and editable by owner. Business duplicate detection uses normalized confirmed basket and pending exact message; fuzzy-equivalent pending drafts may require manual review. One question is stored per customer. If multiple orders are active, ambiguous edits route to manual identification rather than automatically changing a possibly wrong order. Some natural edits require a new explicit instruction or manual owner handling. Owner corrections affect candidate ranking but must not be used to overwrite historical invoices.
- Decision/audit details and trace retention are basic. Costs remain unavailable without configured pricing; trace export, full filter set, backup UI, automatic retention, payment refunds, production OTP, and formal benchmark harness are not complete. These are not claimed finished. The code implements the core rubric flows but requires final hardening.

## Before competition

1. Install on Windows, verify npm production build, run app and inspect every screen against `ui-references.zip`.
2. Add actual keys and download model. Run `app.verify_models` with real Urdu/English audio and photos, including unreadable images and provider failures. Select available model IDs and adjust timeouts accordingly.
3. Verify local model RAM and P50/P95 speed, and run held-out dataset from plan section 18. Test multiple customers, multiple active orders, network outage, restart, import format variations, delivery/packing conflicts, owner corrections and all 25 planned acceptance cases. Validate Urdu PDF rendering visually on the target laptop.
4. Verify live WhatsApp pairing and delivery using the dedicated test account, and clarify submission freeze timing. Use the provided practice dataset only for development, not hardcoded responses.
5. Review limitations; fill gaps as required; freeze verified repository only after testing. No fake traces, tokens, model success or benchmark numbers.
