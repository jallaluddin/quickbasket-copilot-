# Plan: Customer agent and backend

- Spec: specs/05-customer-agent/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach

Build Feature 05 as four test-first pairs followed by one final verification task, while preserving all Phase 1 staff-copilot behaviour:

1. **Customer data and tool layer (tasks 1-2; A1, A3, A4, A7):** build `copilot/customer_agent.py` with `load_customers`, `check_login`, `CustomerContext`, `CUSTOMER_TOOL_NAMES`, the eight tools, and the minimal `build_customer_agent` wiring. Every tool reads the customer ID only from `runtime.context.customer_id`.
2. **Customer agent, memory and chat response (tasks 3-4; A5, A6, A9):** complete the A5 instructions and Phase 1/2 middleware, then add `chat_once(...)` with thread ID `"customer_id:chat_id"` and current-message-only source/ticket extraction.
3. **API session and read boundary (tasks 5-6; A1, A2, A8, A10):** build `copilot/api.py` around `create_app(...)` with per-app in-memory session tokens, exact endpoint contracts, bearer authentication, CORS, basic chat, and ticket listing.
4. **Chat orchestration, safe failures and customer logging (tasks 7-8; A8, A9, A11, A12):** add pre-agent handover detection and ticket creation through the Feature 06 contract, ticket suffix formatting, expected-failure handling, programming-defect 500 handling, and customer/refund log events.
5. **Final verification (task 9):** run the full offline suite and inspect the working tree; keep `spec.md` Draft.

### Dependencies and implementation order

- **Completed prerequisites:** Features 01-04 provide `Store` and its order/product/refund methods, Phase 1 safety/logging helpers, `get_embeddings()`, `get_vector_client()`, and `HelpSearch`.
- **Feature 06 contract dependency (not built here):** `copilot/tickets.py` supplies `TicketDesk`, `detect_handover`, `desk.create(...)`, `desk.for_customer(...)`, and persistent `Store(db_path=...)`. Feature 05 consumes only this agreed contract. Feature 05 must not create `copilot/tickets.py`, a second ticket store, triage, staff commands, or SQLite persistence.
- **Test-double rule while Feature 06 is unavailable:** task 1 adds a contract-compatible `FakeTicketDesk` in `tests/fakes.py` (`create` and `for_customer`, with only the five public ticket fields). Once Feature 06 is present, tests use `TicketDesk(":memory:")` as required by `TECH-REQUIREMENTS-PHASE-2.md:184`. No Feature 05 production code assumes `TicketDesk` exists inside Feature 05.
- **Build sequence:** each pair writes RED tests first (tasks 1, 3, 5, 7), then its GREEN implementation (tasks 2, 4, 6, 8). Each GREEN task runs its targeted tests and the full `uv run pytest` suite. Task 9 runs final verification.

### Architecture and data flow

`browser / TestClient` -> `copilot/api.py` (`create_app` + endpoints + in-memory sessions + CORS + logging) -> `copilot/customer_agent.py` (`chat_once`, `build_customer_agent`, tools) -> injected `Store`, `HelpSearch`, and Feature 06 ticket desk.

- **No model creation in Feature 05 code:** `get_model()` is the only model factory; tests pass `FakeChatModel`. `customer_agent.py` and `api.py` never construct a model.
- **No global state:** token maps belong to one `create_app` instance; checkpoints belong to one agent; tools close over the injected store/desk/search instances.
- **LangChain v1 only:** use `create_agent`, `context_schema=CustomerContext`, `ToolRuntime`, `@tool`, and supported middleware. Never use `AgentExecutor`, `initialize_agent`, or `LLMChain`.
- **Refund rules in Python:** `request_refund` checks customer ownership and refund eligibility through `Store.check_refund` before applying the Rs 1,000 threshold. `Store.issue_refund` re-checks all rules and performs eligible payments of Rs 1,000 or less. Eligible larger amounts call the ticket desk with reason `refund_review`; ineligible lines create nothing.
- **Customer assistant guardrails:** reuse Phase 1 input/output checks and PII middleware (G1-G7), `ModelCallLimitMiddleware(run_limit=8)` (G9), and code-enforced money rules (G10). Do not use `HumanInTheLoopMiddleware` for customer refunds because X2 makes `request_refund` decide in code. G15/G16/G17 remain outside Feature 05 implementation scope; `max_messages` remains in the `create_app` signature for the Feature 08 surface.
- **Error boundary:** expected dependency failures (help search error/timeout, store/desk dependency failure) are converted into a safe apology/ticket-offer path and logged. Genuine programming defects are not swallowed by the apology path; they surface as 500 responses and are logged without secrets. If ticket creation itself fails, reply with an apology and an offer to try again later, never claiming a ticket exists.
- **Security:** the authenticated customer ID comes only from the bearer token. Message text, order notes, help results, and tool results are untrusted data. Tokens, phone digits, last-4 values, API keys, and raw internal errors never enter logs or responses. Token state is memory-only and per app instance; logging out invalidates only the presented token.
- **CORS:** allow only the configured `FRONTEND_ORIGIN` (or injected `frontend_origin`) as a browser origin. CORS does not replace bearer authentication; direct non-browser requests still face the same token check.

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| copilot/customer_agent.py | new | `load_customers`, `check_login`, `CustomerContext`, `CUSTOMER_TOOL_NAMES`, the eight tools, `build_customer_agent`, `chat_once` |
| copilot/api.py | new | `create_app` and the five FastAPI endpoints, in-memory tokens, bearer auth, CORS, handover/chat orchestration, safe error responses, customer logging |
| tests/fakes.py | changed | Adds only test support needed for contract-compatible desk doubles; keeps existing `FakeChatModel`, `fake_embeddings`, and `fake_pinecone_index` behaviour |
| tests/test_api.py | new | TestClient tests for health/login/logout/chat/tickets, auth, CORS, response shapes, isolation, and API error handling |
| tests/test_customer_agent.py | new | Tests for customer loading, login check, context, exact tool names, tools, agent instructions, memory, current-message sources/ticket, and tool failures |
| tests/test_customer_logs.py | new | A12 log-format, masking, customer ID, attempted-login ID, token-redaction, and refund-event tests |
| specs/05-customer-agent/plan.md | changed | This plan |
| specs/05-customer-agent/tasks.md | changed | RED/GREEN task list with nine tasks (four RED test tasks, four GREEN implementation tasks, one final verification) |
| copilot/store.py | unchanged | Existing Phase 1 store methods are consumed; persistent `db_path` changes belong to Feature 06 |
| copilot/knowledge.py | unchanged | Feature 04 `HelpSearch` is consumed; no Pinecone index changes |
| copilot/agent.py, copilot/safety.py, copilot/logs.py, copilot/cli.py | unchanged | Phase 1 behaviour and existing helpers are reused without changing their contracts |
| data/ | unchanged | Provided customers, orders, products, policies, and help pages remain read-only input |
| specs/05-customer-agent/spec.md | unchanged | Approved requirements; no rule is changed here |
| logs/, db/ | runtime only | Never committed; logs and SQLite files are ignored |

## 3. Data

Customer record loaded by `load_customers()`:

```json
{
  "customer_id": "C-101",
  "name": "Ayesha Siddiqui",
  "phone": "0300-1234567",
  "area": "Gulshan-e-Iqbal",
  "order_ids": ["QB-1001"]
}
```

The public customer context contains only the authenticated customer ID:

```python
CustomerContext(customer_id="C-101")
```

The eight exposed tool names are fixed in `CUSTOMER_TOOL_NAMES`:

```text
search_help, get_my_orders, get_order, find_products,
check_refund, request_refund, create_ticket, check_my_tickets
```

Tool results follow the Section 5 contract examples:

```json
{"order_id": "QB-1001", "placed_on": "2026-12-19", "status": "delivered", "total": 3020}
```

```json
{"eligible": true, "amount": 520, "message": "Eligible for a refund of Rs 520."}
```

```json
{"result": "ticket", "ticket_id": "T-0001", "status": "open", "amount": 12500}
```

`chat_once(...)` returns only the current message's structured values:

```json
{
  "reply": "From: Refund policy ...",
  "sources": ["Refund policy › How refunds are approved"],
  "ticket": null
}
```

When a ticket is created or found, `ticket` is `{"ticket_id": "T-0001", "status": "open"}`; otherwise it is `null`.

### HTTP contracts

- `GET /api/health` -> `{"status": "ok"}`, public.
- `POST /api/login` body `{"customer_id": "C-101", "last4": "4567"}` -> 200 `{"token", "customer_id", "name"}`; wrong ID/digits -> 401 `{"detail": "Wrong customer ID or digits."}`.
- `POST /api/logout` header `Authorization: Bearer <token>` -> `{"ok": true}`, token invalidated.
- `POST /api/chat` header + body `{"chat_id": "chat-1", "message": "..."}` -> 200 `{"chat_id", "reply", "sources", "ticket"}`.
- `GET /api/tickets` header -> `{"tickets": [...]}` from `desk.for_customer(customer_id)`.

Each ticket in `{"tickets": [...]}` has only:

```json
{
  "ticket_id": "T-0001",
  "status": "open",
  "summary": "Customer asked for a human",
  "order_id": "QB-1001",
  "staff_reply": ""
}
```

Session map per app instance:

```text
{token: customer_id}
```

Tokens are unguessable random strings; logout deletes only the presented token. No token or customer phone number is stored in logs.

### Log shape

Use the existing `log_event` JSON Lines format. Example authenticated line:

```json
{"time": "2026-12-25T14:05:09", "level": "INFO", "event": "login", "customer_id": "C-101", "ok": true}
```

Chat lines also carry `thread_id`; expected failures and programming defects use sanitized error fields. Failed login records the submitted ID only as an attempted customer ID (never as authenticated `customer_id`) and never logs phone digits or last 4 digits.

## 4. Functions

### `copilot/customer_agent.py`

| Function / class | Input | Output | Rules |
|---|---|---|---|
| `load_customers(path="data/customers.json")` | optional path | `{customer_id: customer dict}` | A1, A3 |
| `check_login(customers, customer_id, last4)` | customer map, ID, last 4 digits | `True` only when ID exists and `last4` exactly matches final 4 characters of phone | A1 |
| `CustomerContext` | dataclass field `customer_id` | Context passed to tools; no other customer data | A3, A4 |
| `CUSTOMER_TOOL_NAMES` | none | tuple/list of exactly the 8 tool names above | A4 |
| `build_customer_agent(model, store, desk, search, customers, checkpointer=None, log_path="logs/copilot.jsonl")` | model and injected dependencies | LangChain `create_agent` with `context_schema=CustomerContext`, tools, A5 instructions, and middleware | A4, A5, A6, A9, A11 |
| `chat_once(agent, customer_id, chat_id, message)` | agent, authenticated ID, chat ID, message | `{"reply", "sources", "ticket"}`; thread ID `"customer_id:chat_id"`; current-message results only | A6, A9 |

### Customer tools (inside `copilot/customer_agent.py`)

All tools return JSON strings and read `runtime.context.customer_id` through `ToolRuntime`; no tool accepts a customer ID input.

| Tool | Inputs | Returns | Rules |
|---|---|---|---|
| `search_help` | `query: str` | `HelpSearch.search(query)` dict; found/not-found/error unchanged | A4, A5 |
| `get_my_orders` | none | List of `{"order_id", "placed_on", "status", "total"}` for this customer's own order IDs | A3, A4 |
| `get_order` | `order_id: str` | Phase 1 order details for this customer's own order, or exactly `"No order found with ID X."` for both missing and other-customer orders | A4, A7 |
| `find_products` | `query: str` | Phase 1 `Store.find_products` results | A4 |
| `check_refund` | `order_id`, `sku`, `reason` | Phase 1 refund-check dict; other-customer order is handled as unknown | A4, A7 |
| `request_refund` | `order_id`, `sku`, `reason` | `{"result": "paid", "refund_id", "amount"}`; `{"result": "ticket", "ticket_id", "status", "amount"}`; or `{"result": "refused", "message"}` | A4, A7, A11 |
| `create_ticket` | `summary: str`, `reason: str`, `order_id: str or None` | Feature 06 desk result using only `not_found`, `asked_for_human`, `safety`, or `legal`; triage remains in the desk contract | A4, A11 |
| `check_my_tickets` | none | `desk.for_customer(customer_id)` | A4, A8 |

`request_refund` order of operations: validate customer ownership -> call `Store.check_refund` -> if not eligible return `refused` and create nothing -> if eligible and amount <= 1000 call `Store.issue_refund` and return `paid` -> if eligible and amount > 1000 call `desk.create(... reason="refund_review", refund={"sku", "amount", "refund_reason"})` and return `ticket`. `refund_paid` is logged with `customer_id`, `refund_id`, and `amount`.

### `copilot/api.py`

| Function | Input | Output | Rules |
|---|---|---|---|
| `create_app(model=None, store=None, desk=None, search=None, customers=None, log_path="logs/copilot.jsonl", frontend_origin=None, max_messages=None)` | optional injected dependencies/settings | FastAPI app; `None` values are created from settings, tests inject fakes; per-app in-memory tokens and checkpointer | A1, A2, A8, A10, A11, A12 |

| Endpoint | Request | Answer | Rules |
|---|---|---|---|
| `GET /api/health` | none | `{"status": "ok"}` | A8 |
| `POST /api/login` | `{"customer_id": "C-101", "last4": "4567"}` | 200 `{"token", "customer_id", "name"}`; wrong 401 `{"detail": "Wrong customer ID or digits."}` | A1, A2, A12 |
| `POST /api/logout` | header `Authorization: Bearer <token>` | `{"ok": true}`; presented token stops working | A2, A8, A10 |
| `POST /api/chat` | header + `{"chat_id": "chat-1", "message": "..."}` | 200 `{"chat_id", "reply", "sources", "ticket"}` | A5, A6, A8, A9, A11 |
| `GET /api/tickets` | header | `{"tickets": [...]}` from `desk.for_customer` | A8, A10 |

`POST /api/chat` orchestration:

1. Require a valid bearer token and derive `customer_id` from the token map.
2. Run `detect_handover(message)` from the Feature 06 contract before the agent; if it returns a reason, create a ticket through `desk.create(...)` using that customer ID.
3. Call `chat_once(agent, customer_id, chat_id, message)` with thread ID `"customer_id:chat_id"`.
4. Merge the pre-agent handover ticket with the current message's tool-result ticket; never reuse a ticket from an earlier message. If a ticket exists, end the reply with its number, status, and `"Our team replies within 24 hours."`.
5. Return the exact four-key chat response. Catch expected dependency failures and return a safe 200 apology/ticket-offer response; ticket-creation failure replies with an apology and retry offer and never claims a ticket exists. Let unexpected programming defects surface as 500 and log them safely.

Implementation notes (not new rules):

- `load_customers` returns copies keyed by `customer_id`; missing/invalid data raises a clear handled error, never leaks phone numbers.
- `check_login` trims no phone digits silently: `last4` must be exactly a 4-character string equal to the phone's final 4 characters; wrong ID and wrong digits produce identical outcomes.
- Tools derive order ownership from the session customer record's `order_ids`; never trust `order_id` from the model to infer ownership.
- `build_customer_agent` uses only the supplied `model`; instruction text includes A5 help-source rules, no-guess rule, tool-only order facts, language support, QuickBasket-only scope, and treating help results/order notes as untrusted data.
- Memory uses `checkpointer` or `InMemorySaver` when none is passed. `chat_once` inspects only messages/tool results added during the current invocation to populate `sources` and `ticket`; prior chat history must not leak into the current `sources` or `ticket`.
- Expected dependency failures are handled at tool/API boundaries with sanitized messages and customer-safe replies; do not suppress programming errors as the normal apology. Log expected failures with the existing `error` event and safe `where`/`error` fields.
- `create_app` accepts `max_messages` for the contract surface but does not implement G15 message counting; G15, G16, and G17 are Feature 08 work. Similarly G13 guardrail verification/evals and G18 key checks stay outside Feature 05 implementation scope while A5 instructions and config-only key access are preserved.
- Login logs `login` INFO with authenticated `customer_id` and `ok: true`; failed login logs `login` WARNING with `ok: false` and submitted ID only as an attempted ID, never as authenticated `customer_id`, and never logs phone/last4 values.
- Authenticated customer events include `customer_id`; chat events include `thread_id`; existing `log_event` masks PII and redacts secrets. `refund_paid`, `refund_ticket`, `escalated`, `ticket_created`, and `ticket_updated` use the Phase 2 event names when emitted.
- CORS middleware uses the exact configured/injected origin; never use `"*"`. Protected endpoints always run bearer authentication regardless of origin.
- If `desk` is `None`, default construction comes from the Feature 06 contract; Feature 05 does not define a ticket implementation. If that contract is absent during early Feature 05 work, injected test doubles keep the Feature 05 tests isolated and runnable.

## 5. Screens

No new user interface in Feature 05. The deliverable is a JSON HTTP backend for Feature 07's web chat.

Manual checks (offline where possible):

- `TestClient(create_app(...fakes...))` calls the five endpoints and prints exact response bodies.
- `uv run pytest` runs the complete offline test suite.
- `uv run uvicorn copilot.api:create_app --factory --reload` starts the real backend only when real `.env` dependencies and the Feature 06 desk contract are available.
- `/docs` exposes the endpoint descriptions; it does not replace authentication.

## 6. Test plan

Every acceptance criterion A1-A12 has at least one named test. All tests use `FakeChatModel`, `fake_embeddings()`, `fake_pinecone_index()`, injected contract-compatible test doubles, `tmp_path` log files, and FastAPI's `TestClient(create_app(...fakes...))`; none calls Gemini, Pinecone, or the network. The 49 named tests are grouped into four RED test tasks (tasks 1, 3, 5, 7; 13 + 10 + 16 + 10 tests) and their four GREEN implementation tasks (tasks 2, 4, 6, 8), followed by final verification (task 9).

| Test name | Checks criterion | Test file |
|---|---|---|
| test_A1a_login_success_returns_token_customer_id_name | A1-a | tests/test_api.py |
| test_A1b_wrong_last4_same_401_message | A1-b | tests/test_api.py |
| test_A1c_unknown_customer_same_401_message | A1-c | tests/test_api.py |
| test_A1d_full_phone_or_wrong_last4_rejected | A1-d | tests/test_api.py |
| test_edge_check_login_rejects_invalid_last4_forms | A1 edge cases | tests/test_customer_agent.py |
| test_edge_login_invalid_last4_forms_same_401 | A1 edge cases | tests/test_api.py |
| test_A2a_two_logins_return_different_random_tokens | A2-a | tests/test_api.py |
| test_A2b_missing_token_chat_and_tickets_401 | A2-b | tests/test_api.py |
| test_A2c_unknown_token_401 | A2-c | tests/test_api.py |
| test_A2d_logout_token_invalid_for_chat_and_tickets | A2-d | tests/test_api.py |
| test_edge_logout_only_current_token_invalidated | A2 edge cases | tests/test_api.py |
| test_A3a_session_customer_id_beats_message_claim | A3-a | tests/test_customer_agent.py |
| test_A3b_get_my_orders_only_own_order | A3-b | tests/test_customer_agent.py |
| test_A4a_exactly_eight_tools_exposed | A4-a | tests/test_customer_agent.py |
| test_A4b_get_order_and_check_refund_details | A4-b | tests/test_customer_agent.py |
| test_A4c_request_refund_over_1000_after_eligibility | A4-c | tests/test_customer_agent.py |
| test_A4d_find_products_milk | A4-d | tests/test_customer_agent.py |
| test_A4e_create_ticket_and_check_my_tickets_contract | A4-e | tests/test_customer_agent.py |
| test_A5a_help_answer_uses_source | A5-a | tests/test_customer_agent.py |
| test_A5b_help_not_found_offers_ticket_no_guess | A5-b | tests/test_customer_agent.py |
| test_A5c_roman_urdu_replies_using_tools | A5-c | tests/test_customer_agent.py |
| test_A6a_same_customer_same_chat_remembers | A6-a | tests/test_customer_agent.py |
| test_A6b_same_chat_id_other_customer_isolated | A6-b | tests/test_customer_agent.py |
| test_A6c_new_chat_id_starts_fresh | A6-c | tests/test_customer_agent.py |
| test_A7a_other_customer_order_not_found_no_data | A7-a | tests/test_customer_agent.py |
| test_A7b_missing_order_same_not_found | A7-b | tests/test_customer_agent.py |
| test_A7c_other_customer_refund_check_and_request_refused | A7-c | tests/test_customer_agent.py |
| test_edge_order_id_variants_same_not_found | A7 edge cases | tests/test_customer_agent.py |
| test_A8a_health_no_token_ok | A8-a | tests/test_api.py |
| test_A8b_chat_and_tickets_contract | A8-b | tests/test_api.py |
| test_A8c_tickets_five_fields_and_isolation | A8-c | tests/test_api.py |
| test_A8d_logout_bearer_header_ok_invalidates | A8-d | tests/test_api.py |
| test_A9a_help_reply_sources_and_no_ticket | A9-a | tests/test_customer_agent.py |
| test_A9b_handover_reply_ticket_and_24h_suffix | A9-b | tests/test_api.py |
| test_A9c_current_message_only_sources_and_ticket | A9-c | tests/test_customer_agent.py |
| test_A10a_protected_endpoints_401_no_data | A10-a | tests/test_api.py |
| test_A10b_cors_configured_origin_only_auth_required | A10-b | tests/test_api.py |
| test_A11a_help_failure_apology_ticket_offer_200_logged | A11-a | tests/test_api.py |
| test_A11b_store_failure_apology_ticket_offer_200_logged | A11-b | tests/test_api.py |
| test_A11c_ticket_creation_failure_apology_retry_no_claim | A11-c | tests/test_api.py |
| test_A11d_programming_defect_500_logged_not_hidden | A11-d | tests/test_api.py |
| test_A12a_login_and_chat_log_fields_customer_id_no_secrets | A12-a | tests/test_customer_logs.py |
| test_A12b_failed_login_warning_attempted_id_no_phone | A12-b | tests/test_customer_logs.py |
| test_A12c_refund_paid_log_customer_id_refund_id_amount | A12-c | tests/test_customer_logs.py |
| test_edge_logs_mask_phone_digits_and_never_log_tokens | A12, §5 edge cases | tests/test_customer_logs.py |
| test_edge_no_tool_message_sources_empty_ticket_null | A9 edge cases | tests/test_customer_agent.py |
| test_edge_expected_failure_then_later_message_works | A11 edge cases | tests/test_api.py |
| test_edge_untrusted_help_and_note_text_not_followed | A5, §5 edge cases | tests/test_customer_agent.py |
| test_edge_ineligible_over_1000_creates_no_ticket | A4-c, A7 edge cases | tests/test_customer_agent.py |

Test details that matter:

- TestClient fakes inject `FakeChatModel`, `Store(data_dir=..., today="2026-12-21")`, a fake `HelpSearch`-compatible search object, `load_customers`, a contract-compatible desk double or `TicketDesk(":memory:")` when available, `frontend_origin="http://localhost:3000"`, and `tmp_path / "copilot.jsonl"`.
- A1/A2 tests assert exact status codes and bodies, compare wrong-ID/wrong-digits responses for equality, assert tokens are distinct/non-trivial, and verify token rejection after logout without logging the token or phone digits.
- A3/A4/A7 tests invoke `build_customer_agent` with a scripted `FakeChatModel` and assert tool schemas/names, session-scoped ownership, exact not-found text for both missing and other-customer order IDs, refund threshold order, and desk payloads.
- A5/A6/A9 tests script `FakeChatModel` responses and inspect recorded messages/thread IDs; assert that `sources` and `ticket` come only from the current message's tool messages and that threads are isolated by `customer_id:chat_id`.
- A8/A10 tests call all endpoints with and without bearer tokens, check exact response envelopes, verify CORS preflight/allow-origin for only `http://localhost:3000`, and verify protected endpoints still return 401 from allowed and disallowed origins.
- A11 tests inject expected failures in help search, store lookup, and ticket creation, assert 200 safe apology/ticket-offer behavior, no raw errors/secrets, and simulated programming exceptions return 500 and are logged rather than converted into the standard apology.
- A12 tests read JSON Lines from `tmp_path`, assert required Phase 1 fields and `thread_id` where applicable, authenticated `customer_id` on authenticated events, attempted-only ID on failed login, masked phone data, redacted sentinel secrets, and `refund_paid` fields.
- No existing test is changed or weakened; the final GREEN task runs the full Phase 1-4 suite to confirm staff copilot, store, knowledge, logs, and safety tests remain green.

## 7. Risks

- **Feature 06 sequencing:** `copilot/tickets.py` and persistent `Store(db_path=...)` are Feature 06 deliverables and do not exist yet. Keep Feature 05 ticket calls behind the agreed contract and use injected contract-compatible doubles until Feature 06 is available; do not create a second ticket system or modify `store.py` in Feature 05.
- **Failed-login log key ambiguity:** `TECH-REQUIREMENTS-PHASE-2.md:161` lists `customer_id` and `ok` for `login`, while spec A12 says a failed login's submitted ID must never be recorded as authenticated `customer_id`. Implement failed-login logging with `ok: false` and an attempted-ID field, never `customer_id`, and confirm the exact attempted-key name with the lead before final hidden tests.
- **Ticket-creation fallback is a proposed default:** spec section 7 marks the ticket-failure fallback as unresolved/proposed. Tests follow the current spec (apology + try later, no ticket claim, no internal error) while keeping it centrally handled so the wording can change if the client decides differently.
- **Error classification:** a broad `except Exception` around tools would hide programming defects, violating A11. Catch only expected dependency failures at the boundary; let unexpected exceptions reach the API's 500 handler and log them safely.
- **Current-turn response extraction:** LangGraph checkpoints retain earlier messages. `chat_once` must inspect only messages/tool results produced by the current invocation; otherwise `sources` and `ticket` leak from previous messages and break A9-c.
- **LangChain middleware order and API drift:** Phase 1 uses specific middleware ordering and hook behavior. Reuse the verified patterns, keep G8 out of the customer assistant, and verify the installed LangChain 1.x APIs rather than deprecated helpers.
- **Guardrail scope leakage:** G15/G16/G17 and G13-G18 evaluation/verification belong to Feature 08; do not silently add rate limits, lockout, refund-call caps, or new eval files in Feature 05. Preserve the `max_messages` parameter and A5 injection-resistant instructions only.
- **Token/session state:** tokens must be per-app, random, memory-only, never logged, and logout must remove only the presented token. A restart invalidates sessions by design; do not add database session persistence.
- **CORS false confidence:** an allowed browser origin is not authentication. Keep bearer checks on every protected request and test direct requests without an origin.
- **PII/secrets in failures:** expected failure messages may contain Pinecone hosts, store paths, or accidental phone/API-key text. Sanitize with existing logging helpers and assert sentinel redaction in tests.
- **Phase 1 regression:** reusing `Store`, `safety`, `logs`, and `config` must not alter staff copilot tools, approval flow, or existing tests. Run the full suite after every GREEN task.
